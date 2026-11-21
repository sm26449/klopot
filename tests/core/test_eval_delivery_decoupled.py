"""Stage B (week audit 2026-11-21): rule evaluation never waits for a send.

A plain rule fire commits its intent (log row + due deliveries) and wakes the
delivery worker; the worker sends in one lane per channel, so a slow channel
holds up neither the engine nor the other channels, and the rows of one
channel keep their order.
"""
from __future__ import annotations

import asyncio
import time
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.channels.manager import DispatchOutcome
from app.core import delivery_worker as dw
from app.core.delivery_worker import DeliveryWorker
from app.core.dispatcher import FireEnvelope, fire
from app.core.engine import RuleEngine
from app.core.state_cache import StateCache
from app.db import get_session_factory
from app.db.models import Delivery, DeliveryState, NotificationLog, Severity, TemplateChannel


async def _slow(self, notif, names, session, **_kw):
    await asyncio.sleep(5)          # a provider that hangs (Kurier / Telegram timeout)
    return DispatchOutcome(succeeded=list(names), failed={})


async def _ok(self, notif, names, session, **_kw):
    return DispatchOutcome(succeeded=list(names), failed={})


async def _rule(db_session, make_rule, make_template, make_channel):
    tpl = make_template(type="door", severity=Severity.warning, title_template="Door open", min_repeat_min=0)
    ch = make_channel(name="sms_slow", rate_limit_per_min=1000)
    rule = make_rule(template_type=tpl.type, condition_expr="door_open", persist_n=1, vars_extract=[])
    db_session.add_all([tpl, ch, rule])
    await db_session.flush()
    db_session.add(TemplateChannel(template_id=tpl.id, channel_id=ch.id, enabled=True, severity_min=Severity.info))
    await db_session.commit()
    engine = RuleEngine()
    engine._cache = StateCache()
    await engine.reload_rules()
    return engine, engine._rules[rule.id]


async def test_a_rule_fire_does_not_wait_for_a_slow_channel(
    db_engine, db_session, make_rule, make_template, make_channel,
):
    engine, rt = await _rule(db_session, make_rule, make_template, make_channel)
    await engine._cache.set("door_open", True)
    woken: list[bool] = []
    with patch("app.channels.manager.ChannelManager.dispatch", new=_slow), \
         patch.object(dw.get_delivery_worker(), "wake", lambda: woken.append(True)):
        started = time.monotonic()
        await engine._eval_rule(rt, now=started)
        took = time.monotonic() - started
    assert took < 1.0, f"evaluation waited for the send ({took:.1f} s)"
    assert woken == [True]
    async with get_session_factory()() as s:
        log = (await s.execute(select(NotificationLog))).scalar_one()
        d = (await s.execute(select(Delivery))).scalar_one()
    assert log.rule_id == rt.rule.id
    assert log.delivery_status.value == "pending"
    # due now, not leased: the worker owns the first attempt
    assert (d.state, d.attempts, d.lease_until) == (DeliveryState.pending, 0, None)

    # ... and the worker then delivers it.
    with patch("app.channels.manager.ChannelManager.dispatch", new=_ok):
        assert await DeliveryWorker().tick() == 1
    async with get_session_factory()() as s:
        log = (await s.execute(select(NotificationLog))).scalar_one()
        assert log.delivery_status.value == "sent"
        assert log.dispatched_to == ["sms_slow"]


async def test_a_background_fire_wakes_the_worker(db_engine, db_session, make_template, make_channel):
    tpl = make_template(type="bg", min_repeat_min=0)
    ch = make_channel(name="ui_bg")
    db_session.add_all([tpl, ch])
    await db_session.flush()
    db_session.add(TemplateChannel(template_id=tpl.id, channel_id=ch.id, enabled=True, severity_min=Severity.info))
    await db_session.commit()
    woken: list[bool] = []
    with patch.object(dw.get_delivery_worker(), "wake", lambda: woken.append(True)):
        async with get_session_factory()() as s:
            r = await fire(FireEnvelope(type="bg", context={}, background_only=True), s)
            await s.commit()
    assert (r.status, woken) == ("pending", [True])


async def test_lanes_run_channels_in_parallel_and_keep_each_channel_in_order(db_engine, db_session):
    """The lane scheduler alone (the send is stubbed): a slow channel does not
    delay a fast one, and one channel's rows go in due order."""
    due = [("sms", 1), ("tg", 2), ("sms", 3), ("tg", 4)]
    order: list[tuple[str, int, str]] = []
    channel_of = dict((i, c) for c, i in due)

    async def fake_one(self, session, delivery_id, mgr, icons, now):
        ch = channel_of[delivery_id]
        order.append((ch, delivery_id, "start"))
        await asyncio.sleep(0.3 if ch == "sms" else 0.2)
        order.append((ch, delivery_id, "end"))
        return True

    class _Row:
        def __init__(self, channel, id_):
            self.channel, self.id = channel, id_

    class _Result:
        def scalars(self):
            return self

        def all(self):
            return [_Row(c, i) for c, i in due]

    class _Session:
        async def execute(self, _q):
            return _Result()

        def get_bind(self):
            raise AssertionError("max_lanes is given")

    with patch.object(DeliveryWorker, "_process_one", fake_one):
        started = time.monotonic()
        n = await DeliveryWorker(max_lanes=8)._process_due(_Session())
        took = time.monotonic() - started
    assert n == 4
    # one after the other: 0.3 + 0.2 + 0.3 + 0.2 = 1.0 s; in lanes: the sms lane, 0.6 s
    assert took < 0.85, f"lanes ran one after the other ({took:.2f} s)"
    ends = [i for _c, i, e in order if e == "end"]
    assert ends.index(2) < ends.index(1), "the fast channel waited for the slow one"
    assert ends.index(1) < ends.index(3) and ends.index(2) < ends.index(4), "a channel's rows were reordered"


@pytest.mark.sqlite
async def test_lanes_fall_back_to_one_at_a_time_on_sqlite(db_session):
    assert DeliveryWorker()._lane_limit(db_session) == 1
    assert DeliveryWorker(max_lanes=3)._lane_limit(db_session) == 3


async def test_wake_runs_a_pass_without_waiting_for_the_poll():
    worker = DeliveryWorker(tick_sec=60)
    passes: list[float] = []

    async def fake_tick():
        passes.append(time.monotonic())
        return 0

    with patch.object(worker, "tick", fake_tick):
        await worker.start()
        try:
            for _ in range(50):
                if passes:
                    break
                await asyncio.sleep(0.01)
            worker.wake()
            for _ in range(50):
                if len(passes) >= 2:
                    break
                await asyncio.sleep(0.01)
        finally:
            await worker.stop()
    assert len(passes) >= 2, "wake() did not start a pass"
    assert passes[1] - passes[0] < 0.5
