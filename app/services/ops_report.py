"""Operations report (week audit 2026-11-21, A4): what should have alerted,
what was sent, what stayed undelivered or without data — over N days.

Read-only. Every query is bounded by the window and by a row cap, and the
arithmetic (matching, percentiles, outage pairing) is done here in Python so
SQLite and MySQL give the same answer. docs/API.md "Operations report".
"""
from __future__ import annotations

import bisect
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..core.operations import OVERDUE_SECONDS
from ..db.models import (
    Delivery,
    DeliveryAttempt,
    DeliveryState,
    NotificationLog,
    Rule,
    RuleTransition,
    SystemEvent,
)
from ..schemas.reports import (
    ChannelSummary,
    ExpectedSection,
    FailedDelivery,
    FiringWithoutRow,
    NotificationSummary,
    OperationsReport,
    Outage,
    ReportWindow,
    RuleNoData,
    SentSection,
    SuppressedType,
    UndeliveredSection,
)
from ..utils.redact import redact_url
from ..utils.time import utc_now

# A firing transition and its notification row are written in the same
# evaluation; the slack covers DATETIME rounding and a slow dispatch.
MATCH_BEFORE = timedelta(seconds=2)
MATCH_AFTER = timedelta(seconds=60)
# Lists are capped; the counts beside them are not.
LIST_CAP = 50
# Rows read per table, a guard for a very busy install.
ROW_CAP = 200_000


def _v(x: object) -> str:
    return str(getattr(x, "value", x))


async def build_report(session: AsyncSession, days: int) -> OperationsReport:
    until = utc_now().replace(microsecond=0)
    since = until - timedelta(days=days)
    notes: list[str] = []
    keep = get_settings().log_retention_days
    if days > keep:
        notes.append(f"Only {keep} days are kept (ALERTD_LOG_RETENTION_DAYS); older rows are gone.")
    for what, col in (("Rule run states", RuleTransition.at), ("Input events", SystemEvent.ts),
                      ("Delivery attempts", DeliveryAttempt.started_at)):
        first = (await session.execute(select(func.min(col)))).scalar_one()
        if first is None or first > since:
            notes.append(f"{what} are recorded only since "
                         f"{first.isoformat() + 'Z' if first else 'never'}; earlier days are not covered.")
    rule_names = dict((await session.execute(select(Rule.id, Rule.name))).all())
    return OperationsReport(
        window=ReportWindow(days=days, since=since, until=until),
        expected=await _expected(session, since, until, rule_names),
        sent=await _sent(session, since, until),
        undelivered=await _undelivered(session, since, until, rule_names),
        notes=notes,
    )


# ── 1. What should have alerted ────────────────────────────────────


async def _expected(session: AsyncSession, since: datetime, until: datetime,
                    rule_names: dict[int, str]) -> ExpectedSection:
    firing = (await session.execute(
        select(RuleTransition.rule_id, RuleTransition.instance, RuleTransition.at)
        .where(RuleTransition.to_state == "firing", RuleTransition.at >= since, RuleTransition.at <= until)
        .order_by(RuleTransition.at).limit(ROW_CAP)
    )).all()
    rows = (await session.execute(
        select(NotificationLog.rule_id, NotificationLog.fired_at,
               NotificationLog.delivery_status, NotificationLog.suppressed_reason)
        .where(NotificationLog.rule_id.is_not(None),
               NotificationLog.fired_at >= since - MATCH_BEFORE,
               NotificationLog.fired_at <= until + MATCH_AFTER)
        .order_by(NotificationLog.fired_at).limit(ROW_CAP)
    )).all()
    by_rule: dict[int, list[tuple[datetime, str]]] = defaultdict(list)
    for rule_id, fired_at, status, reason in rows:
        if rule_id is None:  # excluded by the query; narrows the type
            continue
        by_rule[rule_id].append((fired_at, _v(reason) if reason else _v(status) if status else "unknown"))

    outcomes: Counter[str] = Counter()
    missing: list[FiringWithoutRow] = []
    for rule_id, instance, at in firing:
        logs = by_rule.get(rule_id, [])
        i = bisect.bisect_left(logs, (at - MATCH_BEFORE, ""))
        if i < len(logs) and logs[i][0] <= at + MATCH_AFTER:
            outcomes[logs[i][1]] += 1
        else:
            missing.append(FiringWithoutRow(rule_id=rule_id, rule=rule_names.get(rule_id, f"#{rule_id}"),
                                            instance=instance or "", at=at))
    return ExpectedSection(
        firing_transitions=len(firing), with_notification=len(firing) - len(missing),
        without_notification=len(missing), outcomes=dict(outcomes.most_common()),
        missing=missing[-LIST_CAP:],
    )


# ── 2. What was sent ───────────────────────────────────────────────


async def _sent(session: AsyncSession, since: datetime, until: datetime) -> SentSection:
    in_window = and_(NotificationLog.fired_at >= since, NotificationLog.fired_at <= until)
    total, tests, lat_avg, lat_max = (await session.execute(
        select(func.count(), func.coalesce(func.sum(NotificationLog.is_test), 0),
               func.avg(NotificationLog.dispatch_latency_ms), func.max(NotificationLog.dispatch_latency_ms))
        .where(in_window)
    )).one()
    by_status = {(_v(s) if s else "none"): n for s, n in (await session.execute(
        select(NotificationLog.delivery_status, func.count()).where(in_window)
        .group_by(NotificationLog.delivery_status))).all()}
    suppressed = (await session.execute(
        select(NotificationLog.type, NotificationLog.suppressed_reason, func.count())
        .where(in_window, NotificationLog.suppressed_reason.is_not(None))
        .group_by(NotificationLog.type, NotificationLog.suppressed_reason))).all()
    by_reason: Counter[str] = Counter()
    for _t, reason, n in suppressed:
        by_reason[_v(reason)] += n
    top = sorted(suppressed, key=lambda r: (-r[2], r[0]))[:10]

    deliveries = (await session.execute(
        select(Delivery.channel, Delivery.state, Delivery.attempts)
        .where(Delivery.created_at >= since, Delivery.created_at <= until).limit(ROW_CAP))).all()
    attempts = (await session.execute(
        select(DeliveryAttempt.channel, DeliveryAttempt.outcome, DeliveryAttempt.duration_ms,
               DeliveryAttempt.error, DeliveryAttempt.started_at)
        .where(DeliveryAttempt.started_at >= since, DeliveryAttempt.started_at <= until,
               DeliveryAttempt.kind != "test")
        .order_by(DeliveryAttempt.started_at).limit(ROW_CAP))).all()

    per: dict[str, dict[str, Any]] = defaultdict(lambda: {"states": Counter(), "retried": 0, "outcomes": Counter(),
                                                "durations": [], "error": None, "error_at": None})
    for channel, state, n_attempts in deliveries:
        p = per[channel]
        p["states"][_v(state)] += 1
        p["retried"] += n_attempts > 1
    for channel, outcome, duration, error, started in attempts:
        p = per[channel]
        p["outcomes"][outcome] += 1
        p["durations"].append(duration)
        if outcome != "sent" and error:
            p["error"], p["error_at"] = redact_url(error)[:500], started
    channels = [
        ChannelSummary(
            channel=name, deliveries=sum(p["states"].values()), by_state=dict(p["states"]),
            retried=p["retried"], attempts=len(p["durations"]), attempt_outcomes=dict(p["outcomes"]),
            p95_ms=_p95(p["durations"]), max_ms=max(p["durations"]) if p["durations"] else None,
            last_error=p["error"], last_error_at=p["error_at"],
        )
        for name, p in sorted(per.items())
    ]
    return SentSection(
        notifications=NotificationSummary(
            total=total, tests=int(tests), by_status=by_status, by_suppressed_reason=dict(by_reason.most_common()),
            top_suppressed=[SuppressedType(type=t, reason=_v(r), count=n) for t, r, n in top],
            dispatch_latency_avg_ms=round(lat_avg) if lat_avg is not None else None,
            dispatch_latency_max_ms=lat_max,
        ),
        channels=channels,
    )


def _p95(values: list[int]) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, -(-len(ordered) * 95 // 100) - 1))]


# ── 3. What stayed undelivered, or had no data ─────────────────────


async def _undelivered(session: AsyncSession, since: datetime, until: datetime,
                       rule_names: dict[int, str]) -> UndeliveredSection:
    created = and_(Delivery.created_at >= since, Delivery.created_at <= until)
    failed_q = (select(Delivery.notification_id, NotificationLog.type, Delivery.channel, Delivery.purpose,
                       Delivery.attempts, Delivery.last_error, Delivery.created_at)
                .join(NotificationLog, NotificationLog.id == Delivery.notification_id)
                .where(created, Delivery.state == DeliveryState.failed))
    n_failed = (await session.execute(select(func.count()).select_from(failed_q.subquery()))).scalar_one()
    failed = [FailedDelivery(notification_id=nid, type=t, channel=ch, purpose=pu, attempts=a,
                             error=redact_url(e)[:500] if e else None, created_at=c)
              for nid, t, ch, pu, a, e, c in (await session.execute(
                  failed_q.order_by(Delivery.created_at.desc()).limit(LIST_CAP))).all()]
    now = utc_now()
    overdue = (await session.execute(select(func.count()).select_from(Delivery).where(
        Delivery.state == DeliveryState.pending,
        or_(Delivery.lease_until.is_(None), Delivery.lease_until < now),
        Delivery.next_attempt_at < now - timedelta(seconds=OVERDUE_SECONDS),
    ))).scalar_one()
    # Settled rows only (a pending one may simply not have been tried yet),
    # and only since attempts are recorded at all (0032).
    first_attempt = (await session.execute(select(func.min(DeliveryAttempt.started_at)))).scalar_one()
    no_attempt = 0 if first_attempt is None else (await session.execute(select(func.count()).select_from(Delivery).where(
        created, Delivery.created_at >= first_attempt, Delivery.state != DeliveryState.pending,
        ~select(DeliveryAttempt.id).where(DeliveryAttempt.delivery_id == Delivery.id).exists(),
    ))).scalar_one()

    events = (await session.execute(
        select(SystemEvent.source_name, SystemEvent.event, SystemEvent.ts, SystemEvent.detail)
        .where(SystemEvent.source_kind == "input", SystemEvent.ts >= since, SystemEvent.ts <= until)
        .order_by(SystemEvent.ts, SystemEvent.id).limit(ROW_CAP))).all()
    inputs = _pair(((name, "", ts, event in ("disconnected", "error"), detail)
                    for name, event, ts, detail in events), since, until)

    states = (await session.execute(
        select(RuleTransition.rule_id, RuleTransition.instance, RuleTransition.at,
               RuleTransition.from_state, RuleTransition.to_state, RuleTransition.detail)
        .where(RuleTransition.at >= since, RuleTransition.at <= until,
               or_(RuleTransition.to_state == "no_data", RuleTransition.from_state == "no_data"))
        .order_by(RuleTransition.at, RuleTransition.id).limit(ROW_CAP))).all()
    no_data = _per_rule(_pair(((rule_names.get(rid, f"#{rid}"), inst or "", at, to == "no_data", det)
                               for rid, inst, at, _frm, to, det in states), since, until))

    def worst(items: list[Outage]) -> list[Outage]:
        return sorted(items, key=lambda o: -o.duration_sec)[:LIST_CAP]

    return UndeliveredSection(
        failed_deliveries=n_failed, failed=failed, pending_overdue=overdue,
        input_outages=worst(inputs), rule_no_data=no_data[:LIST_CAP],
        deliveries_without_attempts=no_attempt,
    )


def _pair(changes: Iterable[tuple[str, str, datetime, bool, str | None]],
          since: datetime, until: datetime) -> list[Outage]:
    """(name, instance, ts, is_down, detail) in time order → outages. An "up"
    with no "down" before it in the window started before the window."""
    open_: dict[tuple[str, str], tuple[datetime, str | None]] = {}
    seen: set[tuple[str, str]] = set()
    out: list[Outage] = []
    for name, instance, ts, down, detail in changes:
        key = (name, instance)
        if down:
            open_.setdefault(key, (ts, detail))
        elif key in open_:
            start, why = open_.pop(key)
            out.append(Outage(name=name, instance=instance, started=start, ended=ts,
                              duration_sec=int((ts - start).total_seconds()), detail=why))
        elif key not in seen:
            out.append(Outage(name=name, instance=instance, started=None, ended=ts,
                              duration_sec=int((ts - since).total_seconds()), detail=detail))
        seen.add(key)
    for (name, instance), (start, why) in open_.items():
        out.append(Outage(name=name, instance=instance, started=start, ended=None,
                          duration_sec=int((until - start).total_seconds()), detail=why))
    return out


def _per_rule(periods: list[Outage]) -> list[RuleNoData]:
    """Periods → one line per rule (instance), most time without data first:
    a restart leaves every rule without data for one tick, and a list of those
    would hide the rule that has had none for days."""
    by: dict[tuple[str, str], list[Outage]] = defaultdict(list)
    for p in periods:
        by[(p.name, p.instance)].append(p)
    out = []
    for (name, instance), items in by.items():
        latest = max(items, key=lambda o: o.ended or o.started or datetime.min)
        out.append(RuleNoData(
            rule=name, instance=instance, periods=len(items),
            total_sec=sum(o.duration_sec for o in items),
            longest_sec=max(o.duration_sec for o in items),
            ongoing=any(o.ended is None for o in items), detail=latest.detail,
        ))
    return sorted(out, key=lambda r: (-r.total_sec, r.rule, r.instance))
