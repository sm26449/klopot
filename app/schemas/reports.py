"""``GET /v1/reports/operations`` — what should have alerted, what was sent,
what stayed undelivered, over the last N days (week audit 2026-11-21, A4)."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, PlainSerializer

from .log import _as_utc_iso

UtcTime = Annotated[datetime, PlainSerializer(_as_utc_iso, return_type=str)]


class ReportWindow(BaseModel):
    days: int
    since: UtcTime
    until: UtcTime


# ── 1. What should have alerted ────────────────────────────────────


class FiringWithoutRow(BaseModel):
    """A rule went to ``firing`` and no notification row followed."""
    rule_id: int
    rule: str
    instance: str
    at: UtcTime


class ExpectedSection(BaseModel):
    firing_transitions: int
    with_notification: int
    without_notification: int
    # Outcome of the notification row matched to each firing transition:
    # "sent" / "partial" / "failed" / "pending" / "cancelled", or the
    # suppression reason ("throttled", "gated", …). Each row is matched to
    # one transition at most.
    outcomes: dict[str, int]
    missing: list[FiringWithoutRow]


# ── 2. What was sent ───────────────────────────────────────────────


class SuppressedType(BaseModel):
    type: str
    reason: str
    count: int


class NotificationSummary(BaseModel):
    total: int
    tests: int
    by_status: dict[str, int]
    by_suppressed_reason: dict[str, int]
    top_suppressed: list[SuppressedType]
    dispatch_latency_avg_ms: int | None
    dispatch_latency_max_ms: int | None


class ChannelSummary(BaseModel):
    channel: str
    deliveries: int
    by_state: dict[str, int]
    retried: int
    attempts: int
    attempt_outcomes: dict[str, int]
    p95_ms: int | None
    max_ms: int | None
    last_error: str | None
    last_error_at: UtcTime | None


class SentSection(BaseModel):
    notifications: NotificationSummary
    channels: list[ChannelSummary]


# ── 3. What stayed undelivered, or had no data ─────────────────────


class FailedDelivery(BaseModel):
    notification_id: str
    type: str
    channel: str
    purpose: str
    attempts: int
    error: str | None
    created_at: UtcTime


class Outage(BaseModel):
    """An input down, or a rule without data. ``started`` is None when it
    began before the window; ``ended`` is None while it still lasts."""
    name: str
    instance: str = ""
    started: UtcTime | None
    ended: UtcTime | None
    duration_sec: int
    detail: str | None


class RuleNoData(BaseModel):
    """The time a rule (or one instance of it) spent in ``no_data``."""
    rule: str
    instance: str = ""
    periods: int
    total_sec: int
    longest_sec: int
    ongoing: bool
    detail: str | None   # the latest period's reason (the missing inputs)


class UndeliveredSection(BaseModel):
    failed_deliveries: int
    failed: list[FailedDelivery]
    pending_overdue: int
    input_outages: list[Outage]
    rule_no_data: list[RuleNoData]
    # Settled deliveries with no attempt row: the activity log lost a batch.
    deliveries_without_attempts: int


class OperationsReport(BaseModel):
    window: ReportWindow
    expected: ExpectedSection
    sent: SentSection
    undelivered: UndeliveredSection
    # What the window cannot cover (retention, data recorded only since a release).
    notes: list[str]
    # Sections built from a capped read (``ROW_CAP`` rows): their lists,
    # matches and percentiles are partial. Empty = the whole window was read.
    truncated: list[str] = []

