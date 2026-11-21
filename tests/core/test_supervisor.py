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
