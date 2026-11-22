"""Operations report (week audit 2026-11-21, A4): what should have alerted,
what was sent, what stayed undelivered or without data — over N days.

Read-only. Every query is bounded by the window and by a row cap, and the
arithmetic (matching, percentiles, outage pairing) is done here in Python so
SQLite and MySQL give the same answer. Totals are SQL counts; a section read
from a capped query is named in ``truncated``. docs/API.md "Operations report".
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
from ..core.parametric import param_of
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
# Rows read per table, a guard for a very busy install. A section read from a
# query that hit it is named in the report's ``truncated``.
ROW_CAP = 200_000


def _v(x: object) -> str:
    return str(getattr(x, "value", x))


async def _rows(session: AsyncSession, stmt: Any, section: str, truncated: set[str]) -> list[Any]:
    """At most ``ROW_CAP`` rows of ``stmt``; marks ``section`` when there were more."""
    rows = list((await session.execute(stmt.limit(ROW_CAP + 1))).all())
    if len(rows) > ROW_CAP:
        truncated.add(section)
        del rows[ROW_CAP:]
    return rows


async def build_report(session: AsyncSession, days: int) -> OperationsReport:
    until = utc_now().replace(microsecond=0)
    since = until - timedelta(days=days)
    notes: list[str] = []
    keep = get_settings().log_retention_days
    if days > keep:
        notes.append(f"Only {keep} days are kept (ALERTD_LOG_RETENTION_DAYS); older rows are gone.")
    for what, query in (("Rule run states", select(func.min(RuleTransition.at))),
                        ("Input events", select(func.min(SystemEvent.ts)).where(SystemEvent.source_kind == "input")),
                        ("Delivery attempts", select(func.min(DeliveryAttempt.started_at)))):
        first = (await session.execute(query)).scalar_one()
        if first is None or first > since:
            notes.append(f"{what} are recorded only since "
                         f"{first.isoformat() + 'Z' if first else 'never'}; earlier days are not covered.")
    rules = (await session.execute(select(Rule.id, Rule.name, Rule.for_each))).all()
    rule_names = {rid: name for rid, name, _fe in rules}
    params = {rid: p for rid, _n, fe in rules if (p := param_of(fe))}
    truncated: set[str] = set()
    report = OperationsReport(
        window=ReportWindow(days=days, since=since, until=until),
        expected=await _expected(session, since, until, rule_names, params, truncated),
        sent=await _sent(session, since, until, truncated),
        undelivered=await _undelivered(session, since, until, rule_names, truncated),
        notes=notes,
    )
    report.truncated = sorted(truncated)
    if truncated:
        report.notes.append(f"More than {ROW_CAP} rows in: {', '.join(sorted(truncated))} — lists, matches and "
                     "percentiles there cover the oldest rows only; the totals are complete.")
    return report


# ── 1. What should have alerted ────────────────────────────────────


async def _expected(session: AsyncSession, since: datetime, until: datetime,
                    rule_names: dict[int, str], params: dict[int, str],
                    truncated: set[str]) -> ExpectedSection:
    """Each firing transition is matched to one notification row of its rule
    — of its instance, for a parametric rule — written in the same evaluation,
    and each row to one transition at most: two transitions (two instances, a
    quick re-fire) and one row are one match and one missing row (Codex review
    2026-11-22, CW-04)."""
    in_window = and_(RuleTransition.to_state == "firing", RuleTransition.at >= since, RuleTransition.at <= until)
    n_firing = (await session.execute(select(func.count()).select_from(RuleTransition).where(in_window))).scalar_one()
    firing = await _rows(session, select(RuleTransition.rule_id, RuleTransition.instance, RuleTransition.at)
                         .where(in_window).order_by(RuleTransition.at, RuleTransition.id), "expected", truncated)
    log_window = and_(NotificationLog.rule_id.is_not(None),
                      NotificationLog.fired_at >= since - MATCH_BEFORE,
                      NotificationLog.fired_at <= until + MATCH_AFTER)
    rows = await _rows(session, select(NotificationLog.id, NotificationLog.rule_id, NotificationLog.fired_at,
                                       NotificationLog.delivery_status, NotificationLog.suppressed_reason)
                       .where(log_window).order_by(NotificationLog.fired_at, NotificationLog.id),
                       "expected", truncated)
    # A parametric rule's row carries its instance: recorded in explain.rule
    # (since 1.4, stage C2), or as the parameter in vars_payload ({"n": "f1"}).
    instance_of: dict[str, str] = {}
    if params:
        for nid, rid, payload, explain in await _rows(
                session, select(NotificationLog.id, NotificationLog.rule_id, NotificationLog.vars_payload,
                                NotificationLog.explain)
                .where(log_window, NotificationLog.rule_id.in_(params)).order_by(NotificationLog.fired_at),
                "expected", truncated):
            seen = explain.get("rule") if isinstance(explain, dict) else None
            value = seen.get("instance") if isinstance(seen, dict) else None
            if value is None and isinstance(payload, dict):
                value = payload.get(params[rid])
            if value is not None:
                instance_of[nid] = str(value)
    by_rule: dict[int, list[tuple[datetime, str, str]]] = defaultdict(list)
    for nid, rule_id, fired_at, status, reason in rows:
        if rule_id is None:  # excluded by the query; narrows the type
            continue
        by_rule[rule_id].append((fired_at, nid, _v(reason) if reason else _v(status) if status else "unknown"))
    times = {rid: [r[0] for r in logs] for rid, logs in by_rule.items()}

    used: set[str] = set()
    outcomes: Counter[str] = Counter()
    missing: list[FiringWithoutRow] = []
    for rule_id, instance, at in firing:
        logs = by_rule.get(rule_id, [])
        i = bisect.bisect_left(times.get(rule_id, []), at - MATCH_BEFORE)
        match = None
        while i < len(logs) and logs[i][0] <= at + MATCH_AFTER:
            nid = logs[i][1]
            if nid not in used and instance_of.get(nid, instance or "") == (instance or ""):
                match = logs[i]
                break
            i += 1
        if match is not None:
            used.add(match[1])
            outcomes[match[2]] += 1
        else:
            missing.append(FiringWithoutRow(rule_id=rule_id, rule=rule_names.get(rule_id, f"#{rule_id}"),
                                            instance=instance or "", at=at))
    return ExpectedSection(
        firing_transitions=n_firing, with_notification=len(used),
        without_notification=len(missing), outcomes=dict(outcomes.most_common()),
        missing=missing[-LIST_CAP:],
    )


# ── 2. What was sent ───────────────────────────────────────────────


async def _sent(session: AsyncSession, since: datetime, until: datetime, truncated: set[str]) -> SentSection:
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

    deliveries = await _rows(session, select(Delivery.channel, Delivery.state, Delivery.attempts)
                             .where(Delivery.created_at >= since, Delivery.created_at <= until)
                             .order_by(Delivery.created_at, Delivery.id), "sent", truncated)
    attempts = await _rows(session, select(DeliveryAttempt.channel, DeliveryAttempt.outcome,
                                           DeliveryAttempt.duration_ms, DeliveryAttempt.error,
                                           DeliveryAttempt.started_at)
                           .where(DeliveryAttempt.started_at >= since, DeliveryAttempt.started_at <= until,
                                  DeliveryAttempt.kind != "test")
                           .order_by(DeliveryAttempt.started_at, DeliveryAttempt.id), "sent", truncated)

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
                       rule_names: dict[int, str], truncated: set[str]) -> UndeliveredSection:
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

    # Each input's and rule's last state before the window opens the pairing,
    # so an outage that began earlier and is still open is reported (CW-05).
    is_input = SystemEvent.source_kind == "input"
    ev_cols = (SystemEvent.source_name, SystemEvent.event, SystemEvent.ts, SystemEvent.detail)
    before_ev = (await session.execute(select(*ev_cols).where(SystemEvent.id.in_(
        select(func.max(SystemEvent.id)).where(is_input, SystemEvent.ts < since)
        .group_by(SystemEvent.source_name))))).all()
    events = await _rows(session, select(*ev_cols).where(is_input, SystemEvent.ts >= since, SystemEvent.ts <= until)
                         .order_by(SystemEvent.ts, SystemEvent.id), "undelivered", truncated)

    def input_changes(rows: Iterable[Any]) -> Iterable[tuple[str, str, datetime, bool, str | None]]:
        return ((name, "", ts, event in ("disconnected", "error"), detail) for name, event, ts, detail in rows)

    inputs = _pair(input_changes(events), since, until, before=input_changes(before_ev))

    tr_cols = (RuleTransition.rule_id, RuleTransition.instance, RuleTransition.at,
               RuleTransition.to_state, RuleTransition.detail)
    before_tr = (await session.execute(select(*tr_cols).where(RuleTransition.id.in_(
        select(func.max(RuleTransition.id)).where(RuleTransition.at < since)
        .group_by(RuleTransition.rule_id, RuleTransition.instance))))).all()
    states = await _rows(session, select(*tr_cols)
                         .where(RuleTransition.at >= since, RuleTransition.at <= until,
                                or_(RuleTransition.to_state == "no_data", RuleTransition.from_state == "no_data"))
                         .order_by(RuleTransition.at, RuleTransition.id), "undelivered", truncated)

    def rule_changes(rows: Iterable[Any]) -> Iterable[tuple[str, str, datetime, bool, str | None]]:
        return ((rule_names.get(rid, f"#{rid}"), inst or "", at, to == "no_data", det)
                for rid, inst, at, to, det in rows)

    no_data = _per_rule(_pair(rule_changes(states), since, until, before=rule_changes(before_tr)))

    def worst(items: list[Outage]) -> list[Outage]:
        return sorted(items, key=lambda o: -o.duration_sec)[:LIST_CAP]

    return UndeliveredSection(
        failed_deliveries=n_failed, failed=failed, pending_overdue=overdue,
        input_outages=worst(inputs), rule_no_data=no_data[:LIST_CAP],
        deliveries_without_attempts=no_attempt,
    )


def _pair(changes: Iterable[tuple[str, str, datetime, bool, str | None]],
          since: datetime, until: datetime,
          before: Iterable[tuple[str, str, datetime, bool, str | None]] = ()) -> list[Outage]:
    """(name, instance, ts, is_down, detail) in time order → outages.

    ``before``: each name's last change before the window — a "down" there
    is an outage already open when the window starts (its real start is
    reported; its duration counts inside the window only). An "up" with no
    "down" before it, in the window or before, started at an unknown time
    (retention removed it, or it predates the recording)."""
    open_: dict[tuple[str, str], tuple[datetime, str | None]] = {}
    seen: set[tuple[str, str]] = set()
    out: list[Outage] = []
    for name, instance, ts, down, detail in before:
        seen.add((name, instance))
        if down:
            open_[(name, instance)] = (ts, detail)
    for name, instance, ts, down, detail in changes:
        key = (name, instance)
        if down:
            open_.setdefault(key, (ts, detail))
        elif key in open_:
            start, why = open_.pop(key)
            out.append(Outage(name=name, instance=instance, started=start, ended=ts,
                              duration_sec=int((ts - max(start, since)).total_seconds()), detail=why))
        elif key not in seen:
            out.append(Outage(name=name, instance=instance, started=None, ended=ts,
                              duration_sec=int((ts - since).total_seconds()), detail=detail))
        seen.add(key)
    for (name, instance), (start, why) in open_.items():
        out.append(Outage(name=name, instance=instance, started=start, ended=None,
                          duration_sec=int((until - max(start, since)).total_seconds()), detail=why))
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
