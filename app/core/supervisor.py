"""Supervisor of the essential background components (week audit 2026-11-21,
stage B, "controlled recovery").

Before this, each component was started once by the app lifespan inside a
``try/except`` that only logged: a database hiccup at boot left the service
running without its rule engine for good, a task that died stayed dead, and an
engine stuck in an await was reported ``degraded`` and never recovered.

The supervisor starts each component and, every ``CHECK_SEC``:

- retries a component that failed to start (backoff 1 s → 60 s, for up to
  ``START_GIVE_UP_SEC``);
- restarts a component whose task is gone;
- restarts the rule engine when its loop has not come round for
  ``ENGINE_STALL_RESTART_SEC``.

Restarts are budgeted: ``MAX_RESTARTS`` in ``RESTART_WINDOW_SEC`` per
component. A component that runs out of budget (or of start retries, or
cannot be stopped) is given up: readiness already reports it ``down`` (503),
and with ``ALERTD_EXIT_ON_COMPONENT_FAILURE`` (default on) the process ends
itself with SIGTERM — a clean shutdown, after which gunicorn starts a fresh
worker (or Docker the container). Every step is a ``component`` system event
(activity log, operations report) and counted in
``alertd_component_restarts_total``.

One active instance per database (stage C4, ``app/core/instance_lock.py``):
with a lock, components only start once this instance holds it. Without it
the instance is a standby — API only — and takes over when the lock frees.
An active instance that loses the lock to another one stands down: it ends
itself (``ALERTD_EXIT_ON_COMPONENT_FAILURE``) or stops its components.
Non-essential components (Telegram actions, escalation, digest, …) are only
gated by the lock: they are not restarted, and giving one up never ends the
process.
"""
from __future__ import annotations

import asyncio
import logging
import os
import signal
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from ..metrics import COMPONENT_RESTARTS

logger = logging.getLogger(__name__)

CHECK_SEC = 15.0
ENGINE_STALL_RESTART_SEC = 300.0
MAX_RESTARTS = 5
RESTART_WINDOW_SEC = 1800.0
START_BACKOFF_MAX_SEC = 60.0
START_GIVE_UP_SEC = 600.0
STOP_TIMEOUT_SEC = 15.0


# The components the lifespan puts under the supervisor as essential, by
# supervisor name. Health reads the same list, so a component the supervisor
# keeps alive is one whose death fails readiness (independent review 2026-11-22,
# CW-09). The input manager's health name is ``input_manager`` (``mqtt`` is
# the inputs' connectivity).
ESSENTIAL_COMPONENTS = ("inputs", "engine", "scheduler", "delivery")
HEALTH_NAME = {"inputs": "input_manager"}


@dataclass
class Component:
    """How to drive one background component."""

    name: str
    start: Callable[[], Awaitable[None]]
    stop: Callable[[], Awaitable[None]]
    alive: Callable[[], bool]
    # Seconds since the component last made progress (the engine), or None.
    stalled_for: Callable[[], float] | None = None
    stall_limit: float | None = None
    # Essential: watched, restarted, and giving it up ends the process.
    # Otherwise only started / stopped with the instance lock.
    essential: bool = True
    # Runtime state, owned by the supervisor.
    state: str = "new"            # new | standby | running | start_failed | gave_up
    first_failure: float | None = None
    next_try: float = 0.0
    backoff: float = 1.0
    restarts: deque[float] = field(default_factory=deque)


class Supervisor:
    def __init__(self, *, exit_on_failure: bool = True,
                 clock: Callable[[], float] = time.monotonic,
                 exit_process: Callable[[], None] | None = None,
                 lock: Any = None) -> None:
        self._components: dict[str, Component] = {}
        # An InstanceLock (try_acquire / verify / held / detail), or None.
        self._lock = lock
        self._exit_on_failure = exit_on_failure
        self._clock = clock
        self._exit_process = exit_process or _terminate_self
        self._task: asyncio.Task[None] | None = None
        self._stop_evt = asyncio.Event()
        self._exiting = False

    # ── Lifecycle ──────────────────────────────────────────────────

    async def acquire(self) -> bool:
        """Take the instance lock before the components are added (the
        lifespan). False: this instance starts as a standby."""
        if self._lock is None:
            return True
        if await self._lock.try_acquire():
            return True
        logger.warning("standby: %s — background components stay stopped", self._lock.detail)
        _event("instance", "standby", self._lock.detail)
        return False

    @property
    def active(self) -> bool:
        return self._lock is None or bool(self._lock.held)

    async def add(self, component: Component) -> None:
        """Register and start a component now (the lifespan's start order).
        A failed start is retried by the loop instead of being given up. On a
        standby it waits until this instance becomes active."""
        self._components[component.name] = component
        if not self.active:
            component.state = "standby"
            return
        await self._try_start(component, first=True)

    async def start(self) -> None:
        if self._task is None:
            self._stop_evt.clear()
            self._task = asyncio.create_task(self._run(), name="supervisor")

    async def stop(self) -> None:
        """Stop supervising (first thing on shutdown, so nothing is restarted
        while the lifespan stops the components)."""
        self._stop_evt.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def is_alive(self) -> bool:
        return self._task is not None and not self._task.done()

    def states(self) -> dict[str, str]:
        return {c.name: c.state for c in self._components.values()}

    async def _run(self) -> None:
        while not self._stop_evt.is_set():
            try:
                await asyncio.wait_for(self._stop_evt.wait(), timeout=CHECK_SEC)
                return
            except TimeoutError:
                pass
            try:
                await self.check()
            except Exception:  # pragma: no cover - never kill the supervisor
                logger.exception("supervisor check failed")

    # ── One round ──────────────────────────────────────────────────

    async def check(self) -> None:
        if self._lock is not None and not await self._check_lock():
            return
        for c in list(self._components.values()):
            if c.state in ("gave_up", "standby"):
                continue
            if c.state == "start_failed":
                if self._clock() >= c.next_try:
                    await self._try_start(c)
                continue
            if not c.essential:
                continue
            if not c.alive():
                await self._restart(c, reason="died", detail=f"{c.name} task is not running")
            elif c.stalled_for is not None and c.stall_limit is not None:
                stalled = c.stalled_for()
                if stalled > c.stall_limit:
                    await self._restart(c, reason="stalled",
                                        detail=f"{c.name} made no progress for {int(stalled)} s")

    async def _check_lock(self) -> bool:
        """True when this instance is (still, or now) the active one."""
        lock = self._lock
        if not lock.held:
            if not await lock.try_acquire():
                return False
            logger.warning("this instance is now active: starting the background components")
            _event("instance", "active", "took the instance lock")
            for c in self._components.values():
                if c.state == "standby":
                    c.backoff, c.first_failure = 1.0, None
                    await self._try_start(c)
            return True
        if await lock.verify():
            return True
        # Another instance holds it now: this one must not keep sending.
        logger.critical("instance lock lost: %s", lock.detail)
        _event("instance", "lost", lock.detail)
        if self._exit_on_failure and not self._exiting:
            self._exiting = True
            self._exit_process()
            return False
        for c in self._components.values():
            if c.state in ("running", "start_failed"):
                try:
                    await asyncio.wait_for(c.stop(), timeout=STOP_TIMEOUT_SEC)
                except Exception:
                    logger.exception("%s did not stop cleanly while standing down", c.name)
            c.state = "standby"
        return False

    # ── Internals ──────────────────────────────────────────────────

    async def _try_start(self, c: Component, *, first: bool = False) -> None:
        try:
            await c.start()
        except Exception as e:
            now = self._clock()
            if c.first_failure is None:
                c.first_failure = now
            c.state = "start_failed"
            c.next_try = now + c.backoff
            detail = f"{type(e).__name__}: {e}"[:300]
            logger.exception("%s failed to start; retrying in %.0f s", c.name, c.backoff)
            c.backoff = min(c.backoff * 2, START_BACKOFF_MAX_SEC)
            _event(c.name, "start_failed", detail)
            if now - c.first_failure >= START_GIVE_UP_SEC:
                self._give_up(c, f"could not start for {int(now - c.first_failure)} s ({detail})")
            return
        if not first or c.first_failure is not None:
            _event(c.name, "started", "running again" if c.first_failure is not None else None)
        c.state, c.first_failure, c.backoff = "running", None, 1.0

    async def _restart(self, c: Component, *, reason: str, detail: str) -> None:
        now = self._clock()
        while c.restarts and now - c.restarts[0] > RESTART_WINDOW_SEC:
            c.restarts.popleft()
        if len(c.restarts) >= MAX_RESTARTS:
            self._give_up(c, f"{MAX_RESTARTS} restarts in {int(RESTART_WINDOW_SEC // 60)} min; last: {detail}")
            return
        c.restarts.append(now)
        COMPONENT_RESTARTS.labels(component=c.name, reason=reason).inc()
        logger.error("%s — restarting (%s)", detail, reason)
        _event(c.name, "restarted", f"{reason}: {detail}")
        try:
            await asyncio.wait_for(c.stop(), timeout=STOP_TIMEOUT_SEC)
        except Exception as e:
            self._give_up(c, f"could not be stopped for a restart: {type(e).__name__}")
            return
        c.backoff = 1.0
        await self._try_start(c)

    def _give_up(self, c: Component, why: str) -> None:
        c.state = "gave_up"
        COMPONENT_RESTARTS.labels(component=c.name, reason="gave_up").inc()
        logger.critical("%s given up: %s", c.name, why)
        _event(c.name, "gave_up", why)
        if c.essential and self._exit_on_failure and not self._exiting:
            self._exiting = True
            logger.critical("ending the process so it is started afresh (ALERTD_EXIT_ON_COMPONENT_FAILURE)")
            self._exit_process()


def _event(name: str, event: str, detail: str | None) -> None:
    from .activity import record_event

    record_event(source_kind="component", source_name=name, event=event, detail=detail)


def _terminate_self() -> None:
    # A clean shutdown (the lifespan stops everything, the activity log is
    # flushed); gunicorn then boots a fresh worker, Docker a fresh container.
    os.kill(os.getpid(), signal.SIGTERM)


_supervisor: Supervisor | None = None


def get_supervisor() -> Supervisor:
    global _supervisor
    if _supervisor is None:
        from ..config import get_settings
        from .instance_lock import get_instance_lock

        _supervisor = Supervisor(exit_on_failure=get_settings().exit_on_component_failure,
                                 lock=get_instance_lock())
    return _supervisor
