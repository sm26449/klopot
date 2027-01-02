"""Log query DTOs."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer


# Audit #121 (2026-05-17, v1.3.3): ``notifications_log`` stores all
# timestamps as naive UTC (the engine and dispatcher call
# ``utc_now()`` before insert — see ``app/core/dispatcher.py:171``,
# ``app/core/engine.py:302``). Pydantic's default serializer emits
# the value without any timezone suffix, which the browser then
# parses as LOCAL — operators saw fire times shifted by the local
# offset (e.g. 09:49 displayed for an event that actually fired at
# 12:49 local).
#
# Stamp a ``Z`` suffix on every datetime field so the browser's
# ``new Date(iso)`` correctly interprets the value as UTC and
# displays it in the operator's local time.
def _as_utc_iso(value: datetime | None) -> str | None:
    """Serialize a naive-UTC datetime as a Z-suffixed ISO string."""
    if value is None:
        return None
    # ``isoformat()`` on a naive datetime emits no suffix; append Z
    # to make the wire format unambiguously UTC.
    s = value.isoformat()
    # Defensive: if upstream code ever sends an aware datetime that
    # serializes to ``+00:00``, normalise to Z. If it's offset to
    # something else, keep the offset (would be a separate bug).
    if s.endswith("+00:00"):
        return s[:-6] + "Z"
    if "+" in s[10:] or s.endswith("Z"):
        return s
    return s + "Z"


class LogEntryRead(BaseModel):
    """Read shape for a ``notifications_log`` row."""

    id: str
    template_id: int | None = None
    rule_id: int | None = None
    incident_id: str | None = None
    incident_event: str | None = None
    type: str
    severity: str
    title: str
    message: str | None = None
    vars_payload: dict[str, Any] | None = None
    fired_at: datetime
    dispatched_to: list[str]
    failed_channels: dict[str, str]
    suppressed_reason: str | None = None
    # Settled outcome: sent | partial | failed | suppressed (audit A03).
    # None only for pre-0009 rows the backfill somehow missed.
    delivery_status: str | None = None
    dispatch_latency_ms: int | None = None
    acknowledged_at: datetime | None = None
    acknowledged_by: str | None = None
    snoozed_until: datetime | None = None
    escalated_at: datetime | None = None
    is_test: bool = False
    source: str | None = None
    trace_id: str | None = None

    model_config = ConfigDict(from_attributes=True)

    @field_serializer("fired_at", "acknowledged_at", "snoozed_until", "escalated_at")
    def _serialize_utc_dates(self, value: datetime | None) -> str | None:
        return _as_utc_iso(value)


class DeliveryRead(BaseModel):
    """Operational delivery fields only; frozen credentials never leave the DB."""

    id: int
    channel: str
    purpose: Literal["notification", "escalation"]
    state: Literal["pending", "sent", "failed", "cancelled"]
    attempts: int
    max_attempts: int
    next_attempt_at: datetime | None
    lease_until: datetime | None
    last_error: str | None
    # Provider's message id when the channel reports one (ntfy …).
    provider_ref: str | None = None
    created_at: datetime
    updated_at: datetime

    @field_serializer("next_attempt_at", "lease_until", "created_at", "updated_at")
    def _serialize_utc_dates(self, value: datetime | None) -> str | None:
        return _as_utc_iso(value)


class LogEntryDetail(LogEntryRead):
    deliveries: list[DeliveryRead] = Field(default_factory=list)


# ── Alert explanation: GET /v1/log/{id}/trace (stage C2) ─────────────


class TraceSummary(BaseModel):
    """One line on why this alert went (or did not go) out. ``code`` names the
    message (the admin UI translates it), ``params`` fills it."""
    code: str
    params: dict[str, Any] = Field(default_factory=dict)


class TraceTransition(BaseModel):
    at: datetime
    from_state: str | None = None
    to_state: str
    detail: str | None = None
    instance: str = ""

    @field_serializer("at")
    def _serialize_utc_dates(self, value: datetime | None) -> str | None:
        return _as_utc_iso(value)


class TraceRule(BaseModel):
    id: int
    name: str
    instance: str = ""
    # False: not recorded with the alert — name, condition and values come
    # from today's rule and the alert's context (before 0047, or a row whose
    # decision was recorded without the rule).
    recorded: bool = True
    # "firing", or "recovery" for a recovery notice (its expression is
    # ``recovery`` when the rule has one).
    phase: str = "firing"
    # The condition when it fired (recorded), and now — when it changed since.
    condition: str | None = None
    condition_now: str | None = None
    recovery: str | None = None
    persist_n: int | None = None
    # name → {"value", "age_sec", "state": fresh | stale | missing}; at most
    # 20, text at most 200 characters; ``values_omitted`` counts the rest.
    values: dict[str, Any] = Field(default_factory=dict)
    values_omitted: int = 0
    transitions: list[TraceTransition] = Field(default_factory=list)


class TraceDecision(BaseModel):
    routed: list[str] = Field(default_factory=list)
    channels: list[str] = Field(default_factory=list)
    # Each gate's view in order: {"gate", "ok", …} (docs/API.md).
    steps: list[dict[str, Any]] = Field(default_factory=list)
    inhibited_by: str | None = None
    duplicate_of: str | None = None


class TraceAttempt(BaseModel):
    at: datetime
    channel: str
    attempt_no: int
    outcome: str
    duration_ms: int
    http_status: int | None = None
    error: str | None = None

    @field_serializer("at")
    def _serialize_utc_dates(self, value: datetime | None) -> str | None:
        return _as_utc_iso(value)


class TraceEvent(BaseModel):
    """One step of the timeline: ``kind`` rule | fired | decision | attempt |
    acknowledged | escalated; ``code`` + ``params`` as in the summary."""
    at: datetime
    kind: str
    code: str
    params: dict[str, Any] = Field(default_factory=dict)

    @field_serializer("at")
    def _serialize_utc_dates(self, value: datetime | None) -> str | None:
        return _as_utc_iso(value)


class LogTrace(BaseModel):
    id: str
    # False: the row predates the recorded explanation (migration 0047); what
    # is shown was reconstructed from today's data and may differ.
    recorded: bool
    summary: TraceSummary
    rule: TraceRule | None = None
    decision: TraceDecision | None = None
    deliveries: list[DeliveryRead] = Field(default_factory=list)
    attempts: list[TraceAttempt] = Field(default_factory=list)
    timeline: list[TraceEvent] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
