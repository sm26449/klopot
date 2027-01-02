"""Background delivery worker — retries the transactional outbox (A01).

Polls ``deliveries`` rows that are ``pending`` and due, re-sends each
through the channel manager (so breaker + rate-limit still apply), and
records the attempt with exponential backoff. On process restart the
pending rows are simply still in the DB, so the worker resumes them —
reconciliation needs no special code. Delivery is at-least-once.

It also makes the first attempt of every rule fire (``background_only``):
the engine only commits the intent and calls :meth:`DeliveryWorker.wake`,
so a slow channel never holds up rule evaluation (week audit 2026-11-21,
stage B). Due rows run in one lane per channel — channels in parallel, the
rows of one channel in order, so a slow SMS never delays a Telegram message
and a "resolved" never overtakes its "firing" on the same channel.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import affected_rows, get_session, get_session_factory
from ..db.models import (
    Delivery,
    DeliveryState,
    DeliveryStatus,
    Incident,
    NotificationLog,
    Template,
)
from ..metrics import ESCALATIONS_TOTAL
from ..utils.time import utc_now
from . import gating, outbox

logger = logging.getLogger(__name__)


class DeliveryWorker:
    """One per process. Started/stopped by the app lifespan."""

    _BATCH = 50
    # Channels sent at the same time; each lane has its own DB session. On
    # SQLite (one writer, one shared connection in tests) lanes run one by one.
    MAX_LANES = 8

    def __init__(self, tick_sec: float = 10.0, max_lanes: int | None = None) -> None:
        self._tick_sec = tick_sec
        self._max_lanes = max_lanes
        self._task: asyncio.Task[None] | None = None
        self._stop_evt = asyncio.Event()
        self._wake_evt = asyncio.Event()

    def wake(self) -> None:
        """Run a pass now instead of at the next poll: a delivery became due
        (a background-only fire was just committed). Safe to call any time;
        the poll every ``tick_sec`` stays as the safety net."""
        self._wake_evt.set()

    async def start(self) -> None:
        if self._task is not None:
            return
        self._stop_evt.clear()
        self._task = asyncio.create_task(self._run(), name="delivery-worker")

    async def stop(self) -> None:
        self._stop_evt.set()
        self._wake_evt.set()
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:
                # A task that already died re-raises its exception here. The
                # stop itself succeeded: say why it died and let the
                # supervisor start a fresh one (independent review CW-03).
                logger.exception("delivery worker had died")

    def is_alive(self) -> bool:
        """True if the retry worker task started and is still running (F32)."""
        return self._task is not None and not self._task.done()

    async def _run(self) -> None:
        while not self._stop_evt.is_set():
            # Cleared BEFORE the pass: a wake that arrives during it runs
            # another pass right after, instead of waiting for the poll.
            self._wake_evt.clear()
            try:
                await self.tick()
            except Exception:  # pragma: no cover - never kill the loop
                logger.exception("delivery worker tick failed")
            if self._stop_evt.is_set():
                break
            try:
                await asyncio.wait_for(self._wake_evt.wait(), timeout=self._tick_sec)
            except TimeoutError:
                pass

    async def tick(self) -> int:
        """Process one batch of due deliveries. Returns how many it tried."""
        n = 0
        async for session in get_session():
            n = await self._process_due(session)
            break
        try:
            await self.repair_rollups()
        except Exception:
            logger.exception("delivery worker: rollup repair failed")
        return n

    # Rows older than this are left alone: the race below lasts seconds.
    _REPAIR_WINDOW = timedelta(days=2)
    _REPAIR_BATCH = 100

    async def repair_rollups(self) -> int:
        """Re-roll notifications left ``pending`` although none of their
        channels is (review K16). Returns how many were repaired.

        A resolve cancelling one channel and the worker settling another each
        write the rollup from their own REPEATABLE-READ snapshot; when they
        race, both can write ``pending``. Neither may lock the other's rows
        (the resolve skips locked deliveries so it never waits for a worker
        that may wait for the rule row it holds), so the repair happens here,
        in a fresh transaction: lock the stale log rows (skipping any in use),
        then read their deliveries as of now."""
        from .dedup_claims import release_claim

        pending_channel = select(Delivery.id).where(
            Delivery.notification_id == NotificationLog.id,
            Delivery.purpose == "notification", Delivery.state == DeliveryState.pending,
        ).exists()
        any_channel = select(Delivery.id).where(
            Delivery.notification_id == NotificationLog.id, Delivery.purpose == "notification",
        ).exists()
        async with get_session_factory()() as session:
            logs = (await session.execute(
                select(NotificationLog).where(
                    NotificationLog.delivery_status == DeliveryStatus.pending,
                    NotificationLog.fired_at >= utc_now() - self._REPAIR_WINDOW,
                    any_channel, ~pending_channel,
                ).order_by(NotificationLog.fired_at).limit(self._REPAIR_BATCH)
                .with_for_update(skip_locked=True)
            )).scalars().all()
            for log in logs:
                siblings = (await session.execute(
                    select(Delivery).where(Delivery.notification_id == log.id)
                )).scalars().all()
                outbox.apply_rollup_to_log(log, list(siblings))
                if log.delivery_status in (DeliveryStatus.failed, DeliveryStatus.cancelled) and log.context_hash:
                    await release_claim(session, log.type, log.context_hash, log.id, test=log.is_test)
                    await gating.release_type_reservation(session, log.type, log.id, test=log.is_test)
                logger.warning("notification %s was left pending with every channel settled; now %s",
                               log.id, log.delivery_status)
            await session.commit()
            return len(logs)

    # How long a worker owns a row once it claims it. Covers the retry send
    # so a second worker (or a stuck claim) can't double-send; a crash lets
    # the lease expire and another pass reclaims it (at-least-once).
    _LEASE_SEC = 60

    async def _process_due(self, session: AsyncSession) -> int:
        now = utc_now()
        due = (
            await session.execute(
                select(Delivery)
                .where(
                    Delivery.state == DeliveryState.pending,
                    Delivery.next_attempt_at <= now,
                    # Skip rows currently leased by another attempt — the
                    # dispatcher's in-flight sync attempt, or another worker
                    # (audit F04). A grace window alone is not ownership.
                    or_(Delivery.lease_until.is_(None), Delivery.lease_until < now),
                )
                .order_by(Delivery.next_attempt_at)
                .limit(self._BATCH)
            )
        ).scalars().all()
        if not due:
            return 0

        from ..channels.manager import get_channel_manager
        mgr = get_channel_manager()
        # Cache template icons per type across this batch.
        icons: dict[str, str | None] = {}

        # One lane per channel, in due order. Capture ids up front: each row
        # is committed / rolled back on its own below, which expires the loaded
        # ORM objects, so each one is re-fetched fresh by id.
        lanes: dict[str, list[int]] = {}
        for d in due:
            lanes.setdefault(d.channel, []).append(d.id)

        limit = self._lane_limit(session)
        if limit <= 1 or len(lanes) == 1:
            processed = 0
            for ids in lanes.values():
                for delivery_id in ids:
                    processed += await self._run_one(session, delivery_id, mgr, icons, now)
            return processed

        gate = asyncio.Semaphore(limit)

        async def lane(ids: list[int]) -> int:
            done = 0
            async with gate, get_session_factory()() as lane_session:
                for delivery_id in ids:
                    done += await self._run_one(lane_session, delivery_id, mgr, icons, now)
            return done

        results = await asyncio.gather(*(lane(ids) for ids in lanes.values()), return_exceptions=True)
        for r in results:
            if isinstance(r, BaseException):
                logger.error("delivery lane failed: %r", r)
        return sum(r for r in results if isinstance(r, int))

    def _lane_limit(self, session: AsyncSession) -> int:
        if self._max_lanes is not None:
            return self._max_lanes
        return 1 if session.get_bind().dialect.name == "sqlite" else self.MAX_LANES

    async def _run_one(self, session: AsyncSession, delivery_id: int, mgr: Any,
                       icons: dict[str, str | None], now: datetime) -> int:
        """Send one due row in its own transaction; 1 if this worker sent it."""
        # Commit (and isolate failures) PER delivery so a crash or one bad
        # row can't re-send the earlier settled deliveries of the batch on
        # restart, and a slow send doesn't hold a 50-row transaction open
        # (audit R05).
        try:
            if await self._process_one(session, delivery_id, mgr, icons, now):
                await session.commit()
                return 1
            await session.rollback()  # claim lost to another worker
            return 0
        except Exception:
            logger.exception("delivery %s failed; rolling back", delivery_id)
            await session.rollback()
            # Record a failed attempt out-of-band so a row that throws every
            # time (a bug, not a transport failure) eventually exhausts its
            # retries and goes terminal, instead of being reclaimed and
            # re-thrown forever with its attempt count frozen (audit C-11).
            try:
                d = await session.get(Delivery, delivery_id)
                # Narrow on a local so mypy doesn't assume d.state is still
                # pending after apply_attempt mutates it below.
                was_pending = d is not None and d.state == DeliveryState.pending
                if d is not None and was_pending:
                    outbox.apply_attempt(d, ok=False, error="worker exception during delivery")
                    # If that made the delivery terminal, finish the same
                    # bookkeeping the normal path does: roll the status onto
                    # the log and release the dedup/throttle claim, so the log
                    # doesn't stay 'pending' with the claim held (C-11).
                    if d.state == DeliveryState.failed:
                        await self._finalize_terminal(session, d)
                    await session.commit()
                else:
                    await session.rollback()
            except Exception:
                logger.exception("delivery %s: could not record exception attempt", delivery_id)
                await session.rollback()
            return 0

    async def _finalize_terminal(self, session: AsyncSession, d: Delivery) -> None:
        """Roll a just-failed delivery's status onto its log and release its
        dedup/throttle claim — the terminal-failure bookkeeping the normal path
        does, reused by the worker's exception path (audit C-11)."""
        if d.purpose == "escalation":
            ESCALATIONS_TOTAL.labels(channel=d.channel, outcome="failed").inc()
            return
        log = await session.get(NotificationLog, d.notification_id)
        if log is None:
            return
        siblings = (
            await session.execute(
                select(Delivery).where(Delivery.notification_id == d.notification_id)
            )
        ).scalars().all()
        outbox.apply_rollup_to_log(log, list(siblings))
        if log.delivery_status in (DeliveryStatus.failed, DeliveryStatus.cancelled) and log.context_hash:
            from .dedup_claims import release_claim
            await release_claim(session, log.type, log.context_hash, log.id, test=log.is_test)
            await gating.release_type_reservation(session, log.type, log.id, test=log.is_test)

    async def _process_one(
        self, session: AsyncSession, delivery_id: int, mgr, icons: dict, now,
    ) -> bool:
        """Claim and attempt one delivery (by id, re-fetched fresh). Returns
        True if it was claimed and processed (caller commits), False if it is
        no longer claimable (another worker got it / it settled)."""
        # Atomically claim the row before any I/O: lease it iff it is still
        # pending and unleased (audit F04).
        claim = await session.execute(
            update(Delivery)
            .where(
                Delivery.id == delivery_id,
                Delivery.state == DeliveryState.pending,
                or_(Delivery.lease_until.is_(None), Delivery.lease_until < now),
            )
            .values(lease_until=now + timedelta(seconds=self._LEASE_SEC))
        )
        if affected_rows(claim) != 1:
            return False

        d = await session.get(Delivery, delivery_id)
        if d is None:
            return False
        log = await session.get(NotificationLog, d.notification_id)
        if log is None:
            # The notification row is gone (e.g. retention swept it) — nothing
            # to deliver; close the delivery out.
            d.state = DeliveryState.failed
            d.last_error = "notification row gone"
            d.next_attempt_at = None
            d.attempts += 1
            d.lease_until = None  # settled → release the claim (F04)
            return True
        incident = await session.get(Incident, log.incident_id) if log.incident_id else None
        resolved_firing = incident is not None and incident.resolved_at is not None and log.incident_event == "firing"
        acked_escalation = d.purpose == "escalation" and (
            log.acknowledged_at is not None or (incident is not None and incident.acknowledged_at is not None)
        )
        if resolved_firing or acked_escalation:
            outbox.cancel_delivery(d)
            if d.purpose != "escalation":
                await self._finalize_terminal(session, d)
            return True
        if d.purpose == "escalation" and (
            utc_now() - d.created_at
        ).total_seconds() >= outbox.MAX_DELIVERY_AGE_SEC:
            d.state = DeliveryState.failed
            d.last_error = "escalation expired before delivery"
            d.next_attempt_at = None
            d.lease_until = None
            ESCALATIONS_TOTAL.labels(channel=d.channel, outcome="failed").inc()
            return True
        if d.purpose == "escalation":
            # Fresh reader: do not use a batch's older repeatable-read snapshot
            # to ignore a snooze committed before this attempt.
            async with get_session_factory()() as current:
                permitted = (await current.execute(select(NotificationLog.id).where(
                    NotificationLog.id == log.id, gating.escalation_unmuted(d.channel),
                ))).scalar_one_or_none()
            if permitted is None:
                outbox.apply_deferral(d, reason="snoozed")
                return True
        if log.type not in icons:
            tmpl = (
                await session.execute(select(Template).where(Template.type == log.type))
            ).scalar_one_or_none()
            icons[log.type] = tmpl.icon if tmpl else None
        notif = (
            outbox.escalation_from_log(log, d) if d.purpose == "escalation"
            else outbox.notification_from_log(log, icons[log.type])
        )
        # Retry with the SAME destination config frozen at enqueue (V01).
        # Rows enqueued before V01 have no effective_config → fall back to
        # the legacy override delta merged over the live base config (F03).
        if d.effective_config is not None:
            effective = {d.channel: d.effective_config}
            overrides = None
        else:
            effective = None
            overrides = {d.channel: d.channel_overrides} if d.channel_overrides else None
        # Dispatch through the adapter KIND frozen at enqueue (audit B-02), so a
        # channel repurposed since then can't reinterpret this delivery. None for
        # legacy rows → dispatch falls back to the live channel kind.
        effective_kind = (
            {d.channel: d.effective_kind} if d.effective_kind is not None else None
        )
        outcome = await mgr.dispatch(
            notif, [d.channel], session,
            overrides_by_name=overrides, effective_by_name=effective,
            effective_kind_by_name=effective_kind,
        )
        if d.channel in outcome.provider_refs:
            from .channel_actions import record_provider_reference

            await record_provider_reference(session, d, outcome.provider_refs[d.channel])
        if d.channel in outcome.deferred:
            # Breaker open / rate-limited — reschedule without consuming a
            # retry attempt (audit F22).
            outbox.apply_deferral(d, reason=outcome.deferred[d.channel], delay_sec=outcome.defer_sec.get(d.channel))
        else:
            outbox.apply_attempt(
                d, ok=d.channel in outcome.succeeded,
                error=outcome.failed.get(d.channel), permanent=d.channel in outcome.permanent,
            )
        if d.purpose == "escalation":
            if d.state in (DeliveryState.sent, DeliveryState.failed):
                ESCALATIONS_TOTAL.labels(
                    channel=d.channel,
                    outcome="ok" if d.state == DeliveryState.sent else "failed",
                ).inc()
            return True
        # Roll the whole notification's delivery states up onto the log.
        siblings = (
            await session.execute(
                select(Delivery).where(Delivery.notification_id == d.notification_id)
            )
        ).scalars().all()
        outbox.apply_rollup_to_log(log, list(siblings))

        # If this attempt settled the whole notification into a terminal
        # failure, release its admission claim in the SAME transaction that
        # closes the delivery, mirroring the dispatcher's sync-failure path.
        # Otherwise the claim keeps pointing at the dead id and an identical
        # in-window fire ghost-coalesces onto it as 'pending' with no new
        # delivery (audit V04).
        if log.delivery_status == DeliveryStatus.failed and log.context_hash:
            from .dedup_claims import release_claim
            await release_claim(session, log.type, log.context_hash, log.id, test=log.is_test)
            # Release the per-type cooldown reservation too (audit B-10), so a
            # fire that failed on every channel does not keep the type throttled
            # for the rest of the window. No-op when it held none (min_repeat=0
            # or a sibling already superseded it).
            await gating.release_type_reservation(session, log.type, log.id, test=log.is_test)

        # Account the first successful delivery exactly once — the same
        # idempotent CAS the sync dispatch uses (audit F21/V08). When this retry
        # is the first channel to land, it wins the CAS and counts the fire;
        # when a different channel already counted it synchronously, the CAS is a
        # no-op, so a partial sync success followed by this retry is neither
        # dropped nor double-counted.
        if log.dispatched_to:       # in the notification's own pool (gating.account_first_success)
            await gating.account_first_success(log, session)
        return True


_worker: DeliveryWorker | None = None


def get_delivery_worker() -> DeliveryWorker:
    global _worker
    if _worker is None:
        _worker = DeliveryWorker()
    return _worker
