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


# ── Independent review 2026-11-22: CW-04, CW-05, CW-06 ──────────────────


async def test_one_row_is_matched_to_one_firing_only(db_client, db_session, admin_key, make_rule, make_template):
    """CW-04: two firings (two instances, or a quick re-fire) and one row were
    two matches: the report hid the firing that never got a row."""
    db_session.add(make_template(type="door"))
    plain = make_rule(name="door_v1", template_type="door", condition_expr="x", vars_extract=[])
    para = make_rule(name="ov_v2", template_type="door", condition_expr="x", vars_extract=[],
                     for_each={"n": ["f1", "f2"]})
    db_session.add_all([plain, para])
    await db_session.flush()
    t = utc_now().replace(microsecond=0) - timedelta(hours=2)
    db_session.add_all([
        # a re-fire 20 s later, one row
        RuleTransition(rule_id=plain.id, at=t, from_state="pending", to_state="firing"),
        RuleTransition(rule_id=plain.id, at=t + timedelta(seconds=20), from_state="inactive", to_state="firing"),
        _log("p1", plain.id, t + timedelta(seconds=1)),
        # two instances at once, only f2 has a row
        RuleTransition(rule_id=para.id, at=t, from_state="pending", to_state="firing", instance="f1"),
        RuleTransition(rule_id=para.id, at=t, from_state="pending", to_state="firing", instance="f2"),
        NotificationLog(id="q2", type="door", severity=Severity.warning, title="t", rule_id=para.id,
                        fired_at=t, delivery_status=DeliveryStatus.sent, vars_payload={"n": "f2"}),
    ])
    await db_session.commit()
    expected = (await _report(db_client, admin_key))["expected"]
    assert (expected["firing_transitions"], expected["with_notification"], expected["without_notification"]) == (4, 2, 2)
    assert sorted((m["rule"], m["instance"]) for m in expected["missing"]) == [("door_v1", ""), ("ov_v2", "f1")]


async def test_an_outage_open_since_before_the_window_is_reported(db_client, db_session, admin_key,
                                                                  make_rule, make_template):
    """CW-05: an input down and a rule without data since 8 days, still so,
    vanished from a 7-day report — nothing of them was in the window."""
    db_session.add(make_template(type="door"))
    rule = make_rule(name="meter_v1", template_type="door", condition_expr="x", vars_extract=[])
    db_session.add(rule)
    await db_session.flush()
    now = utc_now().replace(microsecond=0)
    day = timedelta(days=1)
    db_session.add_all([
        SystemEvent(ts=now - 9 * day, source_kind="input", source_name="poll", event="connected"),
        SystemEvent(ts=now - 8 * day, source_kind="input", source_name="poll", event="error", detail="HTTP 500"),
        SystemEvent(ts=now - 8 * day, source_kind="input", source_name="mqtt", event="connected"),
        RuleTransition(rule_id=rule.id, at=now - 8 * day, from_state="inactive", to_state="no_data",
                       detail="missing input: meter.p"),
    ])
    await db_session.commit()
    und = (await _report(db_client, admin_key))["undelivered"]
    [o] = und["input_outages"]                                   # mqtt came up before: no outage
    assert (o["name"], o["ended"], o["detail"]) == ("poll", None, "HTTP 500")
    assert o["started"] is not None
    assert 7 * 86400 - 5 <= o["duration_sec"] <= 7 * 86400 + 5  # counted inside the window
    [r] = und["rule_no_data"]
    assert (r["rule"], r["ongoing"], r["detail"]) == ("meter_v1", True, "missing input: meter.p")


async def test_a_capped_read_is_reported_as_truncated(db_client, db_session, admin_key, make_rule,
                                                      make_template, monkeypatch):
    """CW-06: past ROW_CAP the counts silently shrank."""
    from app.services import ops_report

    monkeypatch.setattr(ops_report, "ROW_CAP", 1)
    db_session.add(make_template(type="door"))
    rule = make_rule(name="door_v1", template_type="door", condition_expr="x", vars_extract=[])
    db_session.add(rule)
    await db_session.flush()
    t = utc_now().replace(microsecond=0) - timedelta(hours=2)
    db_session.add_all([
        RuleTransition(rule_id=rule.id, at=t, from_state="pending", to_state="firing"),
        RuleTransition(rule_id=rule.id, at=t + timedelta(hours=1), from_state="inactive", to_state="firing"),
    ])
    await db_session.commit()
    report = await _report(db_client, admin_key)
    assert report["expected"]["firing_transitions"] == 2      # a SQL count, not the rows read
    assert "expected" in report["truncated"]
    assert any("More than 1 rows" in n for n in report["notes"])


async def test_input_coverage_counts_input_events_only(db_client, db_session, admin_key):
    """CW-06: an old channel event made the input events look recorded."""
    now = utc_now().replace(microsecond=0)
    db_session.add(SystemEvent(ts=now - timedelta(days=30), source_kind="channel", source_name="tg",
                               event="breaker_open"))
    await db_session.commit()
    notes = (await _report(db_client, admin_key))["notes"]
    assert any(n.startswith("Input events are recorded only since never") for n in notes)


async def test_the_recorded_instance_matches_a_parametric_row(db_client, db_session, admin_key,
                                                              make_rule, make_template):
    """Since 1.4 the row records its instance (explain.rule), also when the
    template context lacks the parameter."""
    db_session.add(make_template(type="door"))
    para = make_rule(name="ov_v2", template_type="door", condition_expr="x", vars_extract=[],
                     for_each={"n": ["f1", "f2"]})
    db_session.add(para)
    await db_session.flush()
    t = utc_now().replace(microsecond=0) - timedelta(hours=1)
    db_session.add_all([
        RuleTransition(rule_id=para.id, at=t, from_state="pending", to_state="firing", instance="f1"),
        RuleTransition(rule_id=para.id, at=t, from_state="pending", to_state="firing", instance="f2"),
        NotificationLog(id="r2", type="door", severity=Severity.warning, title="t", rule_id=para.id, fired_at=t,
                        delivery_status=DeliveryStatus.sent, vars_payload={},
                        explain={"v": 1, "rule": {"instance": "f2"}}),
    ])
    await db_session.commit()
    expected = (await _report(db_client, admin_key))["expected"]
    assert [(m["rule"], m["instance"]) for m in expected["missing"]] == [("ov_v2", "f1")]


async def test_the_recorded_instance_counts_after_the_rule_lost_its_for_each(db_client, db_session, admin_key,
                                                                            make_rule, make_template):
    """Readiness review RR-06: the recorded instance was read only for rules
    that are parametric today; after for_each was removed, f2's row matched
    f1 and f2 was reported missing."""
    db_session.add(make_template(type="door"))
    rule = make_rule(name="was_para", template_type="door", condition_expr="x", vars_extract=[])
    db_session.add(rule)
    await db_session.flush()
    t = utc_now().replace(microsecond=0) - timedelta(hours=1)
    db_session.add_all([
        RuleTransition(rule_id=rule.id, at=t, from_state="pending", to_state="firing", instance="f1"),
        RuleTransition(rule_id=rule.id, at=t, from_state="pending", to_state="firing", instance="f2"),
        NotificationLog(id="r2b", type="door", severity=Severity.warning, title="t", rule_id=rule.id, fired_at=t,
                        delivery_status=DeliveryStatus.sent, vars_payload={},
                        explain={"v": 1, "rule": {"instance": "f2"}}),
    ])
    await db_session.commit()
    expected = (await _report(db_client, admin_key))["expected"]
    assert [(m["rule"], m["instance"]) for m in expected["missing"]] == [("was_para", "f1")]
