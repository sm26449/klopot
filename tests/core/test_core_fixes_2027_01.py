"""Regressions found by the independent review of 2027-01-02 (A02 … A19)."""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.core.eval import evaluate
from app.core.manager import VariableConfigError, dry_compile_variable
from app.core.state_cache import StateCache
from app.core.variable_resolver import VariableResolver, VarMapping
from app.schemas.common import VariableSource
from app.utils.cron import cron_next_utc, cron_preview_local

BUCHAREST = ZoneInfo("Europe/Bucharest")


# ── A02: an absent input is unknown, never "false" ────────────────────


@pytest.mark.parametrize("expr, ctx", [
    ("device.on", {}), ("device.on", {"device.on": None}), ("on", {}),
    ("a.alarm or b.alarm", {"b.alarm": False}), ("a.alarm or b.alarm", {"a.alarm": False}),
    ("device.on and x > 1", {"x": 2}),
])
def test_a_condition_without_its_input_waits_for_data(expr: str, ctx: dict) -> None:
    r = evaluate(expr, ctx)
    assert not r.ok and r.missing_input


@pytest.mark.parametrize("expr, ctx, value", [
    ("device.on", {"device.on": False}, False), ("a.alarm or b.alarm", {"b.alarm": True}, True),
    ("a.alarm or false", {}, False), ("a.level or 0", {}, 0), ("(a.level or 0) > 5", {}, False),
    ("a.alarm or b.alarm", {"a.alarm": False, "b.alarm": False}, False), ("coalesce(a.alarm, false)", {}, False),
])
def test_known_values_and_explicit_defaults_still_decide(expr: str, ctx: dict, value: object) -> None:
    r = evaluate(expr, ctx)
    assert r.ok and r.value == value and type(r.value) is type(value)


# ── A11: cron around a clock change ───────────────────────────────────


@pytest.mark.parametrize("expr", ["*/20 * * * *", "30 3 * * *", "30 3,4 * * *", "0 */2 * * *", "@hourly", "15 * * * *"])
@pytest.mark.parametrize("start", [datetime(2027, 10, 30, 20), datetime(2027, 3, 27, 20), datetime(2027, 6, 1)])
def test_every_step_is_later_and_equals_the_preview(expr: str, start: datetime) -> None:
    preview = [d.astimezone(UTC).replace(tzinfo=None) for d in cron_preview_local(expr, start, BUCHAREST, 50)]
    assert preview == sorted(set(preview))
    for minute in range(0, 12 * 60, 7):
        anchor = start + timedelta(minutes=minute)
        assert cron_next_utc(expr, anchor, BUCHAREST) == next(x for x in preview if x > anchor)


def test_the_repeated_hour_fires_a_fixed_time_once_and_an_interval_throughout() -> None:
    # 2027-10-31: 03:00–04:00 happens at 00:00 and again at 01:00 UTC.
    assert cron_next_utc("30 3 * * *", datetime(2027, 10, 31, 1, 10), BUCHAREST) == datetime(2027, 11, 1, 1, 30)
    got = cron_preview_local("*/30 * * * *", datetime(2027, 10, 30, 23, 50), BUCHAREST, 5)
    assert [d.strftime("%H:%M%z") for d in got] == ["03:00+0300", "03:30+0300", "03:00+0200", "03:30+0200", "04:00+0200"]


# ── A04 / A05 / A10: variables ────────────────────────────────────────


def _agg(**kw: object) -> VarMapping:
    return VarMapping(**{"name": "s", "source": "aggregate", "value_type": "number", "topics": ["p/+"],  # type: ignore[arg-type]
                         "aggregate": "sum", "stale_after_sec": 600, "input_id": 1, **kw})


async def test_an_aggregate_moved_to_another_input_forgets_the_old_readings() -> None:
    cache = StateCache()
    res = VariableResolver(cache)
    res.replace_mappings([_agg()])
    await res.handle_inbound("p/a", 10, "mqtt", 1)
    await res.handle_inbound("p/b", 20, "mqtt", 1)
    res.replace_mappings([_agg(input_id=2)])
    await res.recompute_aggregates()
    assert (s := cache.get("s")) is None or s.value is None
    await res.handle_inbound("p/a", 1, "mqtt", 2)
    assert cache.get("s").value == 1


async def test_a_full_aggregate_stays_unknown_when_a_known_member_updates() -> None:
    cache = StateCache()
    res = VariableResolver(cache)
    res._max_agg_members = 2
    res.replace_mappings([_agg()])
    for topic, v in (("p/a", 10), ("p/b", 20), ("p/c", 30), ("p/a", 11), ("p/zzz", None)):
        await res.handle_inbound(topic, v, "mqtt", 1)
    assert cache.get("s").value is None and res.overflowed_aggregates() == ["s"]
    await res.handle_inbound("p/b", None, "mqtt", 1)   # a slot is free again
    assert cache.get("s").value == 11 and not res.overflowed_aggregates()


async def test_one_bad_cron_does_not_stop_the_other_schedules() -> None:
    cache = StateCache()
    res = VariableResolver(cache)
    sched = lambda n, c: VarMapping(name=n, source="schedule", value_type="json", cron=c, constant_value=n)  # noqa: E731
    res.replace_mappings([sched("bad", "99 99 * * *"), sched("good", "* * * * *")])
    t = datetime(2027, 1, 2, 12, 0, 30, tzinfo=BUCHAREST)
    for step in (0, 60):
        await res.evaluate_schedules(t + timedelta(seconds=step))
    assert cache.get("good").value == "good" and cache.get("bad") is None


def test_a_bad_cron_is_refused_when_the_variable_is_saved() -> None:
    dry_compile_variable(VariableSource.schedule, {"cron": "0 6 * * *"})
    with pytest.raises(VariableConfigError, match="cron"):
        dry_compile_variable(VariableSource.schedule, {"cron": "99 99 * * *"})


# ── A19: a stop waits for the write under way ─────────────────────────


async def test_stopping_the_activity_writer_keeps_the_batch_being_written(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import activity

    writer, written, started = activity.ActivityWriter(), [], asyncio.Event()

    async def slow_flush(limit: int | None = None) -> int:
        q = writer._q()
        n = q.qsize()
        batch = [q.get_nowait() for _ in range(n)]
        if batch:
            started.set()
            await asyncio.sleep(0.2)
            written.extend(batch)
        return 0

    monkeypatch.setattr(activity, "_FLUSH_EVERY_SEC", 0.01)
    monkeypatch.setattr(writer, "flush", slow_flush)
    writer.submit("event", {"n": 1})
    await writer.start()
    await started.wait()
    await writer.stop()
    assert len(written) == 1


# ── A13: a test of the digest does not replace the digest ─────────────


async def test_a_test_digest_neither_blocks_nor_counts(db_session) -> None:  # type: ignore[no-untyped-def]
    from app.core.digest import DigestService
    from app.db.models import DeliveryStatus, NotificationLog, Severity, SuppressedReason
    from app.utils.time import utc_now

    def row(i: str, type_: str, **kw: object) -> NotificationLog:
        return NotificationLog(**{"id": i, "type": type_, "severity": Severity.info, "title": "t", "message": "m",
                                  "fired_at": utc_now() - timedelta(hours=1), "context_hash": i, **kw})

    db_session.add_all([
        row("d1", "daily_suppressed_digest", is_test=True, source="api", suppressed_reason=SuppressedReason.throttled),
        row("t1", "noise", is_test=True, suppressed_reason=SuppressedReason.throttled),
        row("r1", "real", is_test=False, suppressed_reason=SuppressedReason.throttled),
        row("r2", "real", is_test=False, delivery_status=DeliveryStatus.sent),
    ])
    await db_session.commit()
    svc = DigestService()
    assert await svc._already_sent_recently() is False
    ctx = await svc.compute_context()
    assert (ctx["total_suppressed"], ctx["dispatched"], ctx["top_types"]) == (1, 1, "real×1")
    db_session.add(row("d2", "daily_suppressed_digest", is_test=False, source="digest"))
    await db_session.commit()
    assert await svc._already_sent_recently() is True
    assert len((await db_session.execute(select(NotificationLog.id))).all()) == 5
