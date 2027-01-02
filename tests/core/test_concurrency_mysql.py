"""Independent-session concurrency tests — MySQL only (CI MySQL gate).

These race two genuinely separate sessions on separate connections, so they
need a database with real row-level locking. SQLite (single writer, in-memory
test harness) can't express the race, so they are marked ``mysql`` and skipped
on the SQLite run. They guard the two hardening invariants the audit added:

- R01: concurrent fires of the same context coalesce to ONE notification
  (the atomic admission claim serialises them).
- F04: concurrent workers claiming the same due delivery send it ONCE (the
  lease compare-and-set lets exactly one win).
"""
from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.channels.manager import DispatchOutcome
from app.core.delivery_worker import DeliveryWorker
from app.core.dispatcher import FireEnvelope, fire
from app.db.models import ChannelKind, Delivery, NotificationLog, Severity, TemplateChannel
from app.utils.time import utc_now

pytestmark = pytest.mark.mysql


async def _ok(self, notif, channel_names, session, overrides_by_name=None, effective_by_name=None, **_kw):
    return DispatchOutcome(succeeded=list(channel_names), failed={})


async def _retry_fail(self, notif, channel_names, session, overrides_by_name=None, effective_by_name=None, **_kw):
    return DispatchOutcome(succeeded=[], failed={c: "sink 503" for c in channel_names})


async def _seed_template(db_session, make_template, make_channel):
    t = make_template(min_repeat_min=0)
    c = make_channel(kind=ChannelKind.ui)
    db_session.add_all([t, c])
    await db_session.flush()
    db_session.add(TemplateChannel(
        template_id=t.id, channel_id=c.id, severity_min=Severity.info, enabled=True,
    ))
    await db_session.commit()
    return t, c


async def test_concurrent_fires_coalesce_to_one(db_session, make_template, make_channel):
    """R01: two sessions fire the identical context at once — the admission
    claim serialises them, so exactly one notification is created and both
    callers get its id."""
    from app.db import session as session_module

    t, _ = await _seed_template(db_session, make_template, make_channel)
    env = FireEnvelope(type=t.type, context={"k": "race"})

    async def one():
        async with session_module._session_factory() as s:
            r = await fire(env, s)
            await s.commit()
            return r

    # Patch ONCE around the gather, never inside the concurrent coroutines:
    # two overlapping `with patch(...)` on the same global corrupt the restore
    # and leak the mock into later tests.
    with patch("app.channels.manager.ChannelManager.dispatch", new=_ok):
        r1, r2 = await asyncio.gather(one(), one())

    assert r1.id == r2.id, "concurrent identical fires must coalesce to one id"
    async with session_module._session_factory() as s:
        rows = (await s.execute(
            select(NotificationLog).where(NotificationLog.type == t.type)
        )).scalars().all()
    assert len(rows) == 1, f"expected one notification, got {len(rows)}"


async def test_concurrent_workers_claim_lease_once(db_session, make_template, make_channel):
    """F04: a pending delivery becomes due; two workers process concurrently.
    The lease compare-and-set lets exactly one claim and send it — the other
    sees it leased and skips, so the channel is dispatched once."""
    from app.db import session as session_module

    t, _ = await _seed_template(db_session, make_template, make_channel)

    # First (sync) attempt fails retryably → one pending delivery.
    async with session_module._session_factory() as s:
        with patch("app.channels.manager.ChannelManager.dispatch", new=_retry_fail):
            r = await fire(FireEnvelope(type=t.type, context={"k": "lease"}), s)
        await s.commit()

    # Make it due now.
    async with session_module._session_factory() as s:
        d = (await s.execute(
            select(Delivery).where(Delivery.notification_id == r.id)
        )).scalar_one()
        d.next_attempt_at = utc_now() - timedelta(seconds=1)
        await s.commit()

    sends: list[int] = []

    async def _ok_counting(self, notif, channel_names, session, overrides_by_name=None, effective_by_name=None, **_kw):
        sends.append(1)
        return DispatchOutcome(succeeded=list(channel_names), failed={})

    async def work():
        async with session_module._session_factory() as s:
            n = await DeliveryWorker()._process_due(s)
            await s.commit()
            return n

    # Patch ONCE around the gather (see the note in the dedup test above).
    with patch("app.channels.manager.ChannelManager.dispatch", new=_ok_counting):
        n1, n2 = await asyncio.gather(work(), work())

    assert n1 + n2 == 1, f"exactly one worker should process the delivery (got {n1}+{n2})"
    assert len(sends) == 1, f"the channel must be dispatched once (got {len(sends)})"


async def test_concurrent_distinct_fires_of_one_type_all_land(db_session, make_template, make_channel):
    """P01: parallel fires of ONE type with DIFFERENT contexts must not block
    each other. The claim read-back used ``is_test IS false``, which MySQL
    cannot use as a key equality: the lookup scanned — and ``FOR UPDATE``
    locked — every claim of the type, so two fires deadlocked (error 1213) and
    the loser's alert was rolled back, neither stored nor sent."""
    from app.db import session as session_module

    t, _ = await _seed_template(db_session, make_template, make_channel)

    async def one(i: int):
        async with session_module._session_factory() as s:
            r = await fire(FireEnvelope(type=t.type, context={"k": f"distinct-{i}"}), s)
            await s.commit()
            return r.id

    rounds, width = 5, 8
    with patch("app.channels.manager.ChannelManager.dispatch", new=_ok):
        ids: list[str] = []
        for n in range(rounds):
            ids += await asyncio.gather(*(one(n * width + i) for i in range(width)))

    assert len(set(ids)) == rounds * width, "every distinct fire gets its own notification"
    async with session_module._session_factory() as s:
        rows = (await s.execute(
            select(NotificationLog.id).where(NotificationLog.type == t.type)
        )).scalars().all()
    assert len(rows) == rounds * width, f"expected {rounds * width} stored notifications, got {len(rows)}"


async def test_worker_lanes_send_each_channel_once_and_settle_the_rollup(db_session, make_template, make_channel):
    """Stage B: background fires to three channels, sent by the worker in one
    lane per channel (separate sessions, at the same time). Each delivery goes
    out once, and every notification ends `sent` even though its siblings were
    settled by different lanes (the rollup repair closes that race)."""
    from app.db import session as session_module

    t = make_template(min_repeat_min=0)
    chans = [make_channel(name=f"lane_{i}", kind=ChannelKind.ui) for i in range(3)]
    db_session.add_all([t, *chans])
    await db_session.flush()
    db_session.add_all([TemplateChannel(template_id=t.id, channel_id=c.id, severity_min=Severity.info, enabled=True)
                        for c in chans])
    await db_session.commit()

    ids = []
    for k in range(4):
        async with session_module._session_factory() as s:
            r = await fire(FireEnvelope(type=t.type, context={"k": k}, background_only=True), s)
            await s.commit()
            ids.append(r.id)

    sends: list[tuple[str, str]] = []

    async def _ok_counting(self, notif, channel_names, session, **_kw):
        await asyncio.sleep(0.05)
        sends.extend((notif.id, c) for c in channel_names)
        return DispatchOutcome(succeeded=list(channel_names), failed={})

    with patch("app.channels.manager.ChannelManager.dispatch", new=_ok_counting):
        worker = DeliveryWorker()
        assert worker._lane_limit(db_session) == DeliveryWorker.MAX_LANES
        assert await worker.tick() == 12

    assert len(sends) == len(set(sends)) == 12
    async with session_module._session_factory() as s:
        rows = (await s.execute(select(NotificationLog).where(NotificationLog.id.in_(ids)))).scalars().all()
        assert sorted(r.delivery_status.value for r in rows) == ["sent"] * 4
        assert all(r.success_counted for r in rows)


async def test_a_background_delivery_is_due_at_once_despite_datetime_rounding(db_session, make_template, make_channel):
    """MySQL DATETIME rounds microseconds: a delivery enqueued at T.9 must not
    be stored as T+1 — the worker woken right after the commit (still at T.9)
    would find it not due and send it only at its next poll, 10 s later."""
    from app.core import delivery_worker as worker_module
    from app.core import dispatcher as dispatcher_module
    from app.core import outbox as outbox_module
    from app.db import session as session_module

    t, _ = await _seed_template(db_session, make_template, make_channel)
    late_in_a_second = utc_now().replace(microsecond=900_000)
    with patch.object(outbox_module, "utc_now", lambda: late_in_a_second), \
         patch.object(dispatcher_module, "utc_now", lambda: late_in_a_second, create=True):
        async with session_module._session_factory() as s:
            r = await fire(FireEnvelope(type=t.type, context={"k": "round"}, background_only=True), s)
            await s.commit()
    with patch.object(worker_module, "utc_now", lambda: late_in_a_second), \
         patch("app.channels.manager.ChannelManager.dispatch", new=_ok):
        async with session_module._session_factory() as s:
            assert await DeliveryWorker()._process_due(s) == 1, "the woken worker did not find the row due"
    async with session_module._session_factory() as s:
        d = (await s.execute(select(Delivery).where(Delivery.notification_id == r.id))).scalar_one()
        assert d.state.value == "sent"


async def test_one_instance_lock_per_database(db_session):
    """Stage C4: the first instance takes the database's instance lock, the
    second is a standby; when the first lets go (or its connection dies) the
    second takes over."""
    from app.core.instance_lock import InstanceLock

    first, second = InstanceLock(), InstanceLock()
    try:
        assert await first.try_acquire() is True
        assert await second.try_acquire() is False
        assert "another instance holds klopot:active:" in (second.detail or "")
        assert await first.verify() is True
        assert await second.verify() is False

        await first._drop()                     # the active process's connection dies
        assert await second.try_acquire() is True
        assert await first.verify() is False    # lost: another instance has it
        assert first.held is False
    finally:
        await first.release()
        await second.release()


async def test_the_instance_lock_takes_no_slot_of_the_application_pool(db_session):
    """Independent review 2026-11-22 CW-10: the lock's connection, held for the
    process's lifetime, came from the application's pool — with
    pool_size=1, max_overflow=0 no request could get a connection."""
    from sqlalchemy import text

    from app.core.instance_lock import InstanceLock
    from app.db.session import get_engine

    app_engine = get_engine()
    pool = app_engine.pool
    before = pool.checkedout() if hasattr(pool, "checkedout") else None
    lock = InstanceLock()
    try:
        assert await lock.try_acquire() is True
        assert lock._conn is not None and lock._conn.engine is not app_engine
        if before is not None:
            assert pool.checkedout() == before
        async with app_engine.connect() as conn:   # the application still connects
            assert (await conn.execute(text("SELECT 1"))).scalar_one() == 1
    finally:
        await lock.release()
    assert lock._engine is None
