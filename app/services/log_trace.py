"""The full explanation of one alert — ``GET /v1/log/{id}/trace`` (week
audit 2026-11-21, stage C2; docs/API.md "Alert explanation").

Puts on one page what was scattered: the rule and its run-state changes
around the fire, what the dispatcher decided and why (recorded when it fired,
``notifications_log.explain``, migration 0047), every delivery and attempt,
the acknowledgement — as a timeline with a one-line summary.

A row from before 0047 has no recorded decision: the rule, the throttle's
previous fire and the snooze in force are then looked up from today's data
and the trace says so (``recorded = false``, a note) — the configuration may
have changed since. Read-only.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.outbox import MAX_ATTEMPTS
from ..db.models import (
    Delivery,
    DeliveryAttempt,
    DeliveryStatus,
    NotificationLog,
    Rule,
    RuleTransition,
    Snooze,
    SnoozeScope,
    Template,
)
from ..schemas.log import (
    DeliveryRead,
    LogTrace,
    TraceAttempt,
    TraceDecision,
    TraceEvent,
    TraceRule,
    TraceSummary,
    TraceTransition,
)
from ..utils.redact import collapse_urls

# Run-state changes shown on each side of the fire.
TRANSITIONS_EACH_SIDE = 5
ATTEMPTS_MAX = 100
# The same bounds as the recorded snapshot (engine.EXPLAIN_MAX_*), for the
# values rebuilt from an alert's context.
VALUES_MAX = 20
TEXT_MAX = 200


def _safe(x: Any) -> Any:
    """Error text, details and the summary's parameters as the trace returns
    them: every URL reduced to scheme://host (a webhook token sits in the
    path), recursively — old rows were stored before some adapters scrubbed
    their errors (readiness review RR-04)."""
    if isinstance(x, str):
        return collapse_urls(x)
    if isinstance(x, dict):
        return {k: _safe(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_safe(v) for v in x]
    return x


def _bounded(value: Any) -> Any:
    if isinstance(value, str) and len(value) > TEXT_MAX:
        return value[: TEXT_MAX - 1] + "…"
    if not isinstance(value, (str, int, float, bool, type(None))):
        return str(value)[:TEXT_MAX]
    return value


def _v(x: object) -> str | None:
    return None if x is None else str(getattr(x, "value", x))


def _iso(dt: datetime | None) -> str | None:
    return None if dt is None else dt.replace(microsecond=0).isoformat() + "Z"


async def delivery_reads(session: AsyncSession, notif_id: str) -> list[DeliveryRead]:
    """The deliveries of one notification, as the log detail shows them."""
    rows = (await session.execute(
        select(Delivery).where(Delivery.notification_id == notif_id)
        .order_by(Delivery.purpose, Delivery.channel, Delivery.id))).scalars().all()
    return [
        DeliveryRead.model_validate({
            "id": d.id, "channel": d.channel, "purpose": d.purpose, "state": d.state,
            "attempts": d.attempts, "max_attempts": MAX_ATTEMPTS,
            "next_attempt_at": d.next_attempt_at, "lease_until": d.lease_until,
            "last_error": collapse_urls(d.last_error),
            "created_at": d.created_at, "updated_at": d.updated_at,
        })
        for d in rows
    ]


async def build_trace(session: AsyncSession, row: NotificationLog) -> LogTrace:
    explain: dict[str, Any] = row.explain or {}
    recorded = bool(explain)
    notes: list[str] = [] if recorded else ["reconstructed"]

    decision = None
    if recorded and ("steps" in explain or "inhibited_by" in explain):
        decision = TraceDecision(
            routed=explain.get("routed") or [], channels=explain.get("channels") or [],
            steps=explain.get("steps") or [], inhibited_by=explain.get("inhibited_by"),
            duplicate_of=explain.get("duplicate_of"))

    rule = await _rule(session, row, explain.get("rule"))
    if recorded and rule is not None and not rule.recorded:
        notes.append("rule_reconstructed")
    steps = list(decision.steps) if decision else await _reconstructed_steps(session, row)
    summary = _summary(row, steps, decision)
    summary.params = _safe(summary.params)

    deliveries = await delivery_reads(session, row.id)
    attempts = [
        TraceAttempt(at=a.started_at, channel=a.channel, attempt_no=a.attempt_no, outcome=a.outcome,
                     duration_ms=a.duration_ms, http_status=a.http_status,
                     error=collapse_urls(a.error) if a.error else None)
        for a in (await session.execute(
            select(DeliveryAttempt).where(DeliveryAttempt.notification_id == row.id)
            .order_by(DeliveryAttempt.started_at, DeliveryAttempt.id).limit(ATTEMPTS_MAX))).scalars()
    ]
    return LogTrace(id=row.id, recorded=recorded, summary=summary, rule=rule, decision=decision,
                    deliveries=deliveries, attempts=attempts,
                    timeline=_timeline(row, rule, summary, attempts), notes=notes)


# ── The rule ──────────────────────────────────────────────────────


async def _rule(session: AsyncSession, row: NotificationLog, seen: dict[str, Any] | None) -> TraceRule | None:
    if row.rule_id is None:
        return None
    current = await session.get(Rule, row.rule_id)
    if current is None and not seen:
        return None
    instance = str((seen or {}).get("instance") or "")
    if seen:
        out = TraceRule(id=row.rule_id, name=seen.get("name") or (current.name if current else f"#{row.rule_id}"),
                        instance=instance, condition=seen.get("condition"), recovery=seen.get("recovery"),
                        phase=seen.get("phase") or "firing",
                        persist_n=seen.get("persist_n"), values=seen.get("values") or {},
                        values_omitted=int(seen.get("values_omitted") or 0))
    else:
        # Not recorded: the context the alert was rendered with is what is
        # known — bounded like a recorded snapshot (RR-08).
        context = [(k, v) for k, v in (row.vars_payload or {}).items() if not k.startswith("_")]
        out = TraceRule(id=row.rule_id, name=current.name if current else f"#{row.rule_id}", recorded=False,
                        phase="recovery" if row.incident_event == "resolved" else "firing",
                        persist_n=current.persist_n if current else None,
                        values={k: {"value": _bounded(v)} for k, v in context[:VALUES_MAX]},
                        values_omitted=max(0, len(context) - VALUES_MAX))
    if current is not None and current.condition_expr != out.condition:
        out.condition_now = current.condition_expr
    out.transitions = await _transitions(session, row, instance if seen else None)
    return out


async def _transitions(session: AsyncSession, row: NotificationLog, instance: str | None) -> list[TraceTransition]:
    same = RuleTransition.rule_id == row.rule_id
    if instance is not None:
        same = and_(same, RuleTransition.instance == instance)
    cols = (RuleTransition.at, RuleTransition.from_state, RuleTransition.to_state, RuleTransition.detail,
            RuleTransition.instance)
    before = (await session.execute(
        select(*cols).where(same, RuleTransition.at <= row.fired_at)
        .order_by(RuleTransition.at.desc(), RuleTransition.id.desc()).limit(TRANSITIONS_EACH_SIDE))).all()
    after = (await session.execute(
        select(*cols).where(same, RuleTransition.at > row.fired_at)
        .order_by(RuleTransition.at, RuleTransition.id).limit(TRANSITIONS_EACH_SIDE))).all()
    return [TraceTransition(at=at, from_state=f, to_state=t, detail=_safe(d), instance=i or "")
            for at, f, t, d, i in [*reversed(before), *after]]


# ── The decision of a row recorded before 0047 ────────────────────


async def _reconstructed_steps(session: AsyncSession, row: NotificationLog) -> list[dict[str, Any]]:
    reason = _v(row.suppressed_reason)
    if reason == "throttled":
        template = (await session.execute(select(Template).where(Template.type == row.type))).scalars().first()
        prev = (await session.execute(
            select(NotificationLog.id, NotificationLog.fired_at).where(
                NotificationLog.type == row.type, NotificationLog.is_test == row.is_test,
                NotificationLog.fired_at < row.fired_at,
                NotificationLog.delivery_status.in_([DeliveryStatus.sent, DeliveryStatus.partial]))
            .order_by(NotificationLog.fired_at.desc()).limit(1))).first()
        step: dict[str, Any] = {"gate": "throttle", "ok": False}
        if template is not None:
            step["min_repeat_min"] = template.min_repeat_min
        if prev is not None:
            step.update(last_fired_at=_iso(prev[1]), previous_id=prev[0])
            if template is not None:
                step["free_at"] = _iso(prev[1] + timedelta(minutes=template.min_repeat_min))
        return [step]
    if reason == "snoozed":
        targets = [and_(Snooze.scope == SnoozeScope.type, Snooze.target.in_([row.type, "*"]))]
        if row.rule_id is not None:
            targets.append(and_(Snooze.scope == SnoozeScope.rule, Snooze.target == str(row.rule_id)))
        s = (await session.execute(select(Snooze).where(
            or_(*targets), Snooze.created_at <= row.fired_at, Snooze.until > row.fired_at)
            .order_by(Snooze.id.desc()).limit(1))).scalars().first()
        if s is not None:
            return [{"gate": "snooze", "ok": False, "snooze": {
                "id": s.id, "scope": _v(s.scope), "target": s.target, "until": _iso(s.until), "reason": s.reason}}]
    return []


# ── Summary and timeline ──────────────────────────────────────────


def _step(steps: list[dict[str, Any]], gate: str) -> dict[str, Any] | None:
    return next((s for s in steps if s.get("gate") == gate), None)


def _summary(row: NotificationLog, steps: list[dict[str, Any]], decision: TraceDecision | None) -> TraceSummary:
    reason = _v(row.suppressed_reason)
    if reason == "throttled":
        s = _step(steps, "throttle") or {}
        return TraceSummary(code="throttled", params={k: s[k] for k in ("last_fired_at", "free_at", "min_repeat_min",
                                                                       "reserved_by") if k in s})
    if reason == "snoozed":
        snooze = _step(steps, "snooze")
        if snooze:
            return TraceSummary(code="snoozed", params=snooze["snooze"])
        cs = _step(steps, "channel_snooze")
        return TraceSummary(code="snoozed_channels", params={"removed": cs["removed"]} if cs else {})
    if reason == "below_gate":
        s = _step(steps, "delivery_gate") or {}
        return TraceSummary(code="below_gate", params={k: s.get(k) for k in ("variable", "value", "min")})
    if reason == "gated":
        quiet = _step(steps, "quiet_hours")
        routed = (decision.routed if decision else None)
        if decision is not None and not routed:
            return TraceSummary(code="no_route")
        if quiet:
            return TraceSummary(code="quiet_hours", params={"removed": quiet["removed"]})
        return TraceSummary(code="gated")
    if reason == "inhibited":
        return TraceSummary(code="inhibited", params={"by": decision.inhibited_by if decision else None})
    if reason == "duplicate":
        return TraceSummary(code="duplicate", params={"of": decision.duplicate_of if decision else None})
    if reason in ("disabled", "unknown_type"):
        return TraceSummary(code=reason)
    if reason is not None:
        return TraceSummary(code="suppressed", params={"reason": reason})
    status = _v(row.delivery_status) or "pending"
    muted = [r["channel"] for s in steps if s.get("gate") == "quiet_hours" for r in s.get("removed", [])]
    muted += [c for s in steps if s.get("gate") == "channel_snooze" for c in s.get("removed", [])]
    params: dict[str, Any] = {"channels": list(row.dispatched_to or [])}
    if row.failed_channels:
        params["failed"] = dict(row.failed_channels)
    if muted:
        params["muted"] = muted
    return TraceSummary(code=status, params=params)


_ORDER = {"rule": 0, "fired": 1, "decision": 2, "attempt": 3, "escalated": 4, "acknowledged": 5}


def _timeline(row: NotificationLog, rule: TraceRule | None, summary: TraceSummary,
              attempts: list[TraceAttempt]) -> list[TraceEvent]:
    out: list[TraceEvent] = []
    for t in rule.transitions if rule else []:
        out.append(TraceEvent(at=t.at, kind="rule", code="transition", params={
            "from": t.from_state, "to": t.to_state, "detail": t.detail, "instance": t.instance}))
    out.append(TraceEvent(at=row.fired_at, kind="fired", code="fired", params={
        "source": row.source, "incident_id": row.incident_id, "incident_event": row.incident_event,
        "test": bool(row.is_test)}))
    out.append(TraceEvent(at=row.fired_at, kind="decision", code=summary.code, params=summary.params))
    for a in attempts:
        out.append(TraceEvent(at=a.at, kind="attempt", code=a.outcome, params={
            "channel": a.channel, "attempt_no": a.attempt_no, "duration_ms": a.duration_ms,
            "http_status": a.http_status, "error": a.error}))
    if row.escalated_at:
        out.append(TraceEvent(at=row.escalated_at, kind="escalated", code="escalated"))
    if row.acknowledged_at:
        out.append(TraceEvent(at=row.acknowledged_at, kind="acknowledged", code="acknowledged",
                              params={"by": row.acknowledged_by}))
    return sorted(out, key=lambda e: (e.at, _ORDER.get(e.kind, 9)))
