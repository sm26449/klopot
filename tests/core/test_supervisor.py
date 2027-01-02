"""Controlled recovery of the essential components (week audit 2026-11-21,
stage B): retry a failed start, restart a dead or stuck component within a
budget, then give up — and end the process so it is started afresh."""
from __future__ import annotations

from sqlalchemy import select

from app.core import supervisor as sup
from app.core.activity import get_activity_writer
from app.core.supervisor import Component, Supervisor
from app.db.models import SystemEvent


class _Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


class _Fake:
    """A component whose start can fail and whose task can die or hang."""

    def __init__(self, *, fail_starts: int = 0) -> None:
        self.fail_starts = fail_starts
        self.running = False
        self.starts = 0
        self.stops = 0
        self.stalled = 0.0
        self.stop_hangs = False

    async def start(self) -> None:
        self.starts += 1
        if self.fail_starts > 0:
            self.fail_starts -= 1
            raise ConnectionError("database is not there yet")
        self.running, self.stalled = True, 0.0

    async def stop(self) -> None:
        self.stops += 1
        if self.stop_hangs:
            raise TimeoutError
        self.running = False

    def alive(self) -> bool:
        return self.running

    def component(self, name: str = "engine", **kw) -> Component:
        return Component(name, self.start, self.stop, self.alive, **kw)


def _supervisor(clock: _Clock, exits: list[bool], exit_on_failure: bool = True) -> Supervisor:
    return Supervisor(exit_on_failure=exit_on_failure, clock=clock, exit_process=lambda: exits.append(True))


async def _events(db_session) -> list[tuple[str, str]]:
    await get_activity_writer().flush()
    rows = (await db_session.execute(select(SystemEvent).where(SystemEvent.source_kind == "component")
                                      .order_by(SystemEvent.id))).scalars()
    return [(e.source_name, e.event) for e in rows]


async def test_a_start_that_fails_is_retried_with_backoff_until_it_works(db_session):
    clock, exits, fake = _Clock(), [], _Fake(fail_starts=2)
    s = _supervisor(clock, exits)
    await s.add(fake.component())                 # boot: the database is not up
    assert (fake.starts, s.states()) == (1, {"engine": "start_failed"})
    await s.check()                               # too early: backoff 1 s
    assert fake.starts == 1
    clock.t += 1
    await s.check()                               # fails again, next in 2 s
    clock.t += 1
    await s.check()
    assert fake.starts == 2
    clock.t += 1
    await s.check()                               # now it starts
    assert (fake.starts, fake.running, s.states()) == (3, True, {"engine": "running"})
    assert await _events(db_session) == [("engine", "start_failed")] * 2 + [("engine", "started")]
    assert exits == []


async def test_a_dead_task_is_restarted(db_session):
    clock, exits, fake = _Clock(), [], _Fake()
    s = _supervisor(clock, exits)
    await s.add(fake.component("delivery"))
    fake.running = False                          # the task died
    await s.check()
    assert (fake.stops, fake.starts, fake.running) == (1, 2, True)
    assert await _events(db_session) == [("delivery", "restarted"), ("delivery", "started")]


async def test_a_stuck_engine_is_restarted(db_session):
    clock, exits, fake = _Clock(), [], _Fake()
    s = _supervisor(clock, exits)
    await s.add(fake.component(stalled_for=lambda: fake.stalled, stall_limit=300))
    fake.stalled = 299
    await s.check()
    assert fake.starts == 1                       # inside the limit: left alone
    fake.stalled = 301
    await s.check()
    assert (fake.stops, fake.starts) == (1, 2)
    events = await _events(db_session)
    assert events[0] == ("engine", "restarted")


async def test_too_many_restarts_give_up_and_end_the_process(db_session):
    clock, exits, fake = _Clock(), [], _Fake()
    s = _supervisor(clock, exits)
    await s.add(fake.component())
    for _ in range(sup.MAX_RESTARTS):
        fake.running = False
        await s.check()
        clock.t += 60
    assert exits == [] and s.states() == {"engine": "running"}
    fake.running = False
    await s.check()                               # the sixth inside 30 min
    assert s.states() == {"engine": "gave_up"} and exits == [True]
    await s.check()                               # given up: left alone, no second exit
    assert exits == [True] and fake.starts == 1 + sup.MAX_RESTARTS
    assert (await _events(db_session))[-1] == ("engine", "gave_up")


async def test_old_restarts_leave_the_budget():
    clock, exits, fake = _Clock(), [], _Fake()
    s = _supervisor(clock, exits)
    await s.add(fake.component())
    for _ in range(sup.MAX_RESTARTS * 2):
        fake.running = False
        await s.check()
        clock.t += sup.RESTART_WINDOW_SEC / sup.MAX_RESTARTS + 1
    assert exits == [] and s.states() == {"engine": "running"}


async def test_a_component_that_cannot_be_stopped_is_given_up():
    clock, exits, fake = _Clock(), [], _Fake()
    s = _supervisor(clock, exits)
    await s.add(fake.component(stalled_for=lambda: 999, stall_limit=300))
    fake.stop_hangs = True
    await s.check()
    assert s.states() == {"engine": "gave_up"} and exits == [True]


async def test_start_retries_give_up_after_ten_minutes_and_can_keep_running():
    clock, exits, fake = _Clock(), [], _Fake(fail_starts=10_000)
    s = _supervisor(clock, exits, exit_on_failure=False)
    await s.add(fake.component("inputs"))
    while s.states()["inputs"] == "start_failed":
        clock.t += sup.START_BACKOFF_MAX_SEC
        await s.check()
    assert s.states() == {"inputs": "gave_up"}
    assert exits == []                            # ALERTD_EXIT_ON_COMPONENT_FAILURE=false


async def test_the_supervisor_loop_checks_and_stops(monkeypatch):
    clock, exits, fake = _Clock(), [], _Fake()
    monkeypatch.setattr(sup, "CHECK_SEC", 0.01)
    s = _supervisor(clock, exits)
    await s.add(fake.component())
    await s.start()
    assert s.is_alive()
    fake.running = False
    import asyncio
    for _ in range(100):
        if fake.starts >= 2:
            break
        await asyncio.sleep(0.01)
    await s.stop()
    assert fake.starts >= 2 and not s.is_alive()


async def test_the_input_manager_can_be_started_again_after_a_failed_start(db_engine, monkeypatch):
    """It marked itself started before loading, so a failed load left a
    manager that every later start() skipped — the supervisor could never
    bring the inputs back."""
    from app.core.manager import InputManager

    mgr = InputManager()
    calls = {"n": 0}

    async def load(session, reload=False):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("database is not there yet")

    monkeypatch.setattr(mgr, "_load", load)
    import pytest
    with pytest.raises(ConnectionError):
        await mgr.start()
    assert not mgr._started and not mgr.is_alive()
    await mgr.start()
    assert calls["n"] == 2 and mgr.is_alive()
    await mgr.stop()


# ── One active instance per database (stage C4) ───────────────────


class _Lock:
    """Stands in for InstanceLock."""

    def __init__(self, free: bool) -> None:
        self.free, self.held, self.detail = free, False, None

    async def try_acquire(self) -> bool:
        self.held = self.free
        self.detail = None if self.free else "another instance holds klopot:active:alertd"
        return self.held

    async def verify(self) -> bool:
        if not self.free:
            self.held = False
        return self.held


async def test_a_standby_starts_nothing_until_it_takes_the_lock(db_session):
    clock, exits, engine, telegram, lock = _Clock(), [], _Fake(), _Fake(), _Lock(free=False)
    s = Supervisor(exit_on_failure=True, clock=clock, exit_process=lambda: exits.append(True), lock=lock)
    assert await s.acquire() is False
    await s.add(engine.component("engine"))
    await s.add(Component("telegram", telegram.start, telegram.stop, lambda: True, essential=False))
    await s.check()
    assert (engine.starts, telegram.starts) == (0, 0)
    assert s.states() == {"engine": "standby", "telegram": "standby"}
    lock.free = True                       # the active instance went away
    await s.check()
    assert (engine.starts, telegram.starts) == (1, 1) and s.states() == {"engine": "running", "telegram": "running"}
    assert exits == []
    events = await _events(db_session)
    assert ("instance", "standby") in events and ("instance", "active") in events


async def test_losing_the_lock_ends_the_process():
    clock, exits, engine, lock = _Clock(), [], _Fake(), _Lock(free=True)
    s = Supervisor(exit_on_failure=True, clock=clock, exit_process=lambda: exits.append(True), lock=lock)
    assert await s.acquire() is True
    await s.add(engine.component())
    lock.free = False                      # another instance took it
    await s.check()
    assert exits == [True]


async def test_losing_the_lock_without_exit_stops_everything_and_waits():
    clock, exits, engine, lock = _Clock(), [], _Fake(), _Lock(free=True)
    s = Supervisor(exit_on_failure=False, clock=clock, exit_process=lambda: exits.append(True), lock=lock)
    await s.acquire()
    await s.add(engine.component())
    lock.free = False
    await s.check()
    assert (engine.stops, engine.running, s.states(), exits) == (1, False, {"engine": "standby"}, [])
    lock.free = True
    await s.check()
    assert engine.running and s.states() == {"engine": "running"}


async def test_a_non_essential_component_is_not_restarted_and_never_ends_the_process():
    clock, exits, svc = _Clock(), [], _Fake(fail_starts=10_000)
    s = _supervisor(clock, exits)
    await s.add(Component("digest", svc.start, svc.stop, lambda: False, essential=False))
    while s.states()["digest"] == "start_failed":
        clock.t += sup.START_BACKOFF_MAX_SEC
        await s.check()
    assert s.states() == {"digest": "gave_up"} and exits == []


async def test_sqlite_always_holds_the_instance_lock(db_engine):
    from app.core.instance_lock import InstanceLock

    lock = InstanceLock()
    assert await lock.try_acquire() is True and await lock.verify() is True
    await lock.release()


# ── Independent review 2026-11-22 CW-03: a worker that died with an exception ──


async def _dead_worker():
    """The real DeliveryWorker whose task ended with an exception."""
    import asyncio

    from app.core.delivery_worker import DeliveryWorker

    worker = DeliveryWorker()

    async def boom() -> None:
        raise RuntimeError("worker crashed")

    worker._task = asyncio.create_task(boom())
    await asyncio.sleep(0)
    assert not worker.is_alive()
    return worker


async def test_stopping_a_dead_worker_does_not_raise():
    worker = await _dead_worker()
    await worker.stop()                    # the old stop re-raised RuntimeError here
    assert worker._task is None


async def test_a_worker_that_died_with_an_exception_is_restarted_not_given_up():
    for exit_on_failure in (True, False):
        worker = await _dead_worker()
        starts: list[bool] = []

        async def start(w=worker) -> None:
            starts.append(True)

        clock, exits = _Clock(), []
        s = _supervisor(clock, exits, exit_on_failure=exit_on_failure)
        comp = Component("delivery", start, worker.stop, worker.is_alive)
        await s.add(comp)                  # start() is a no-op: the task stays dead
        await s.check()
        assert s.states() == {"delivery": "running"} and exits == []
        assert len(starts) == 2 and worker._task is None
