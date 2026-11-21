"""GET /v1/reports/operations (week audit 2026-11-21, A4): what should have
alerted, what was sent, what stayed undelivered — over a window of days."""
from __future__ import annotations

from datetime import timedelta

from app.db.models import (
    Delivery,
    DeliveryAttempt,
    DeliveryState,
    DeliveryStatus,
    NotificationLog,
    RuleTransition,
    Severity,
    SuppressedReason,
    SystemEvent,
)
from app.services.ops_report import _p95
from app.utils.time import utc_now


def _log(id_, rule_id, at, *, status=DeliveryStatus.sent, reason=None, type_="door"):
    return NotificationLog(id=id_, type=type_, severity=Severity.warning, title="t", rule_id=rule_id,
                           fired_at=at, delivery_status=status, suppressed_reason=reason,
                           dispatch_latency_ms=120 if status == DeliveryStatus.sent else None)


async def _report(db_client, admin_key, days=7):
    r = await db_client.get("/v1/reports/operations", params={"days": days}, headers={"X-API-Key": admin_key})
    assert r.status_code == 200, r.text
    return r.json()


async def test_requires_a_read_key_and_bounds_the_window(db_client, admin_key):
    assert (await db_client.get("/v1/reports/operations")).status_code == 401
    for days in (0, 91):
        r = await db_client.get("/v1/reports/operations", params={"days": days},
                                headers={"X-API-Key": admin_key})
        assert r.status_code == 422


async def test_an_empty_install_reports_zeros_and_says_what_is_not_covered(db_client, admin_key):
    body = await _report(db_client, admin_key)
    assert body["window"]["days"] == 7
    assert body["expected"]["firing_transitions"] == 0
    assert body["sent"]["notifications"]["total"] == 0
    assert body["undelivered"]["failed_deliveries"] == 0
    assert any("Rule run states" in n for n in body["notes"])


async def test_a_firing_without_a_row_is_listed(db_client, db_session, admin_key, make_rule, make_template):
    db_session.add(make_template(type="door"))
    rule = make_rule(name="door_open_v1", template_type="door", condition_expr="x", vars_extract=[])
    db_session.add(rule)
    await db_session.flush()
    now = utc_now().replace(microsecond=0)
    t1, t2, t3 = now - timedelta(hours=5), now - timedelta(hours=3), now - timedelta(hours=1)
    db_session.add_all([
        RuleTransition(rule_id=rule.id, at=t1, from_state="pending", to_state="firing"),
        RuleTransition(rule_id=rule.id, at=t2, from_state="inactive", to_state="firing"),
        RuleTransition(rule_id=rule.id, at=t3, from_state="pending", to_state="firing", instance="f3"),
        _log("n1", rule.id, t1 + timedelta(seconds=1)),
        _log("n2", rule.id, t2, status=DeliveryStatus.suppressed, reason=SuppressedReason.throttled),
        # a row two minutes later belongs to nothing: t3 stays without a notification
        _log("n3", rule.id, t3 + timedelta(minutes=2)),
    ])
    await db_session.commit()
    expected = (await _report(db_client, admin_key))["expected"]
    assert (expected["firing_transitions"], expected["with_notification"], expected["without_notification"]) == (3, 2, 1)
    assert expected["outcomes"] == {"sent": 1, "throttled": 1}
    assert [(m["rule"], m["instance"]) for m in expected["missing"]] == [("door_open_v1", "f3")]


async def test_channels_failures_and_lost_attempt_rows(db_client, db_session, admin_key):
    now = utc_now().replace(microsecond=0)
    db_session.add_all([_log("a", None, now - timedelta(hours=2)),
                        _log("b", None, now - timedelta(hours=1), status=DeliveryStatus.failed)])
    await db_session.flush()
    ok = Delivery(notification_id="a", channel="tg", state=DeliveryState.sent, attempts=2,
                  idempotency_key="k1", created_at=now - timedelta(hours=2), updated_at=now)
    bad = Delivery(notification_id="b", channel="sms", state=DeliveryState.failed, attempts=5,
                   idempotency_key="k2", last_error="HTTP 429: Rate limit", created_at=now - timedelta(hours=1),
                   updated_at=now)
    lost = Delivery(notification_id="a", channel="ui", state=DeliveryState.sent, attempts=1,
                    idempotency_key="k3", created_at=now - timedelta(hours=2), updated_at=now)
    db_session.add_all([ok, bad, lost])
    await db_session.flush()
    db_session.add_all([
        DeliveryAttempt(delivery_id=ok.id, notification_id="a", channel="tg", kind="alert", attempt_no=1,
                        started_at=now - timedelta(hours=2), duration_ms=10_000, outcome="timeout",
                        error="Telegram API timeout"),
        DeliveryAttempt(delivery_id=ok.id, notification_id="a", channel="tg", kind="alert", attempt_no=2,
                        started_at=now - timedelta(hours=2), duration_ms=300, outcome="sent"),
        DeliveryAttempt(delivery_id=bad.id, notification_id="b", channel="sms", kind="alert", attempt_no=1,
                        started_at=now - timedelta(hours=1), duration_ms=900, outcome="failed",
                        error="HTTP 429: Rate limit"),
        # a channel test is not traffic
        DeliveryAttempt(delivery_id=None, channel="tg", kind="test", started_at=now, duration_ms=1, outcome="sent"),
    ])
    await db_session.commit()
    body = await _report(db_client, admin_key)
    tg = next(c for c in body["sent"]["channels"] if c["channel"] == "tg")
    assert (tg["deliveries"], tg["retried"], tg["attempts"], tg["max_ms"]) == (1, 1, 2, 10_000)
    assert tg["attempt_outcomes"] == {"timeout": 1, "sent": 1}
    assert tg["last_error"] == "Telegram API timeout"
    assert body["sent"]["notifications"]["by_status"] == {"sent": 1, "failed": 1}
    und = body["undelivered"]
    assert und["failed_deliveries"] == 1
    assert [(f["channel"], f["attempts"], f["error"]) for f in und["failed"]] == [("sms", 5, "HTTP 429: Rate limit")]
    assert und["deliveries_without_attempts"] == 1          # "lost" (ui)


async def test_input_outages_and_rules_without_data(db_client, db_session, admin_key, make_rule, make_template):
    db_session.add(make_template(type="door"))
    rule = make_rule(name="meter_v1", template_type="door", condition_expr="x", vars_extract=[])
    db_session.add(rule)
    await db_session.flush()
    now = utc_now().replace(microsecond=0)
    h = timedelta(hours=1)
    db_session.add_all([
        # recovered from an outage that began before the window
        SystemEvent(ts=now - 6 * 24 * h, source_kind="input", source_name="mqtt", event="recovered",
                    detail="down 3 h"),
        SystemEvent(ts=now - 3 * h, source_kind="input", source_name="mqtt", event="error", detail="MqttError"),
        SystemEvent(ts=now - 3 * h + timedelta(seconds=4), source_kind="input", source_name="mqtt",
                    event="recovered", detail="down 4 s (MqttError)"),
        SystemEvent(ts=now - 2 * h, source_kind="input", source_name="poll", event="error", detail="HTTP 500"),
        RuleTransition(rule_id=rule.id, at=now - 5 * h, from_state="inactive", to_state="no_data",
                       detail="missing input: meter.p"),
        RuleTransition(rule_id=rule.id, at=now - 4 * h, from_state="no_data", to_state="inactive"),
        # a restart: one more short gap, still open
        RuleTransition(rule_id=rule.id, at=now - timedelta(seconds=30), from_state="inactive",
                       to_state="no_data", detail="restart"),
    ])
    await db_session.commit()
    und = (await _report(db_client, admin_key))["undelivered"]
    outages = {(o["name"], o["started"] is None, o["ended"] is None): o for o in und["input_outages"]}
    assert outages[("mqtt", False, False)]["duration_sec"] == 4
    assert outages[("mqtt", False, False)]["detail"] == "MqttError"
    assert outages[("poll", False, True)]["duration_sec"] >= 7200      # still down
    assert ("mqtt", True, False) in outages                             # began before the window
    [r] = und["rule_no_data"]
    assert (r["rule"], r["periods"], r["longest_sec"], r["ongoing"], r["detail"]) == (
        "meter_v1", 2, 3600, True, "restart")
    assert 3630 <= r["total_sec"] <= 3635          # the open gap runs until the report's "now"


def test_p95():
    assert _p95([]) is None
    assert _p95([5]) == 5
    assert _p95(list(range(1, 101))) == 95
    assert _p95(list(range(1, 21))) == 19
