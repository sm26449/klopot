"""One active Klopot per database (week audit 2026-11-21, stage C4).

Two processes on the same database — a second ``docker compose up`` in the
source checkout, a restored copy pointed at production, a deploy that left the
old container running — would each evaluate every rule and each send every
due delivery. The rc.9 review reproduced such a collision.

A MySQL named lock (``GET_LOCK``) held on a dedicated connection decides who
is active. The lock belongs to that connection: when the process dies, or the
connection drops, MySQL releases it, and a standby instance takes over on its
next check. Without the lock an instance is a **standby**: it serves the API
but starts no background component, and readiness says so (503). SQLite has
one process by construction: the lock is always held.
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

logger = logging.getLogger(__name__)

LOCK_PREFIX = "klopot:active:"


class InstanceLock:
    def __init__(self) -> None:
        self._conn: AsyncConnection | None = None
        # The lock's connection comes from an engine of its own, not from the
        # application's pool, which it would hold for good (CW-10).
        self._engine: AsyncEngine | None = None
        self._name: str | None = None
        self.held = False
        # Why this instance is not active, for health ("another instance …").
        self.detail: str | None = None

    async def _connection(self) -> tuple[AsyncConnection | None, str]:
        from ..db.session import create_dedicated_engine, get_engine

        if get_engine().dialect.name != "mysql":
            return None, ""
        if self._conn is None or self._conn.closed:
            if self._engine is None:
                self._engine = create_dedicated_engine()
            self._conn = await self._engine.connect()
            db = (await self._conn.execute(text("SELECT DATABASE()"))).scalar_one() or "default"
            # GET_LOCK names are at most 64 characters.
            self._name = (LOCK_PREFIX + str(db))[:64]
        return self._conn, self._name or ""

    async def try_acquire(self) -> bool:
        """Take the lock if it is free. Never waits."""
        try:
            conn, name = await self._connection()
            if conn is None:
                self.held, self.detail = True, None
                return True
            got = (await conn.execute(text("SELECT GET_LOCK(:n, 0)"), {"n": name})).scalar_one()
            if got == 1:
                self.held, self.detail = True, None
                logger.info("instance lock %s acquired: this instance is active", name)
                return True
            holder = (await conn.execute(text("SELECT IS_USED_LOCK(:n)"), {"n": name})).scalar_one()
            self.held = False
            self.detail = f"another instance holds {name} (connection {holder})"
            return False
        except Exception as e:
            await self._drop()
            self.held = False
            self.detail = f"instance lock unavailable: {type(e).__name__}"
            logger.warning("instance lock: %s", self.detail)
            return False

    async def verify(self) -> bool:
        """Still ours? Also keeps the connection from idling out. On a lost
        connection the lock is gone with it: try to take it again."""
        if not self.held:
            return False
        try:
            conn, name = await self._connection()
            if conn is None:
                return True
            mine = (await conn.execute(
                text("SELECT IS_USED_LOCK(:n) = CONNECTION_ID()"), {"n": name})).scalar_one()
            if mine == 1:
                return True
        except Exception as e:
            logger.warning("instance lock check failed (%s); taking it again", type(e).__name__)
            await self._drop()
        self.held = False
        return await self.try_acquire()

    async def release(self) -> None:
        if self._conn is not None and self.held and self._name:
            try:
                await self._conn.execute(text("SELECT RELEASE_LOCK(:n)"), {"n": self._name})
            except Exception:  # pragma: no cover - the connection closing releases it anyway
                pass
        self.held = False
        await self._drop()
        engine, self._engine = self._engine, None
        if engine is not None:
            await engine.dispose()

    async def _drop(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                await conn.invalidate()
            except Exception:  # pragma: no cover
                pass
            try:
                await conn.close()
            except Exception:  # pragma: no cover
                pass

    def snapshot(self) -> dict[str, Any]:
        return {"held": self.held, "detail": self.detail}


_lock: InstanceLock | None = None


def get_instance_lock() -> InstanceLock:
    global _lock
    if _lock is None:
        _lock = InstanceLock()
    return _lock


def standby_detail() -> str | None:
    """Why this process is a standby, or None when it is active — or has not
    tried the lock at all (a test app, a script without the lifespan)."""
    lock = _lock
    if lock is None or lock.held or lock.detail is None:
        return None
    return lock.detail
