"""GET /v1/log/{id}/trace — one alert explained (stage C2)."""
from __future__ import annotations

from datetime import timedelta

from app.core.dispatcher import FireEnvelope, fire
from app.db.models import (
    ChannelKind,
    Delivery,
    DeliveryAttempt,
    DeliveryStatus,
    NotificationLog,
    RuleTransition,
    Severity,
    SuppressedReason,
    TemplateChannel,
    ThrottleState,
)
from app.utils.time import utc_now


def _h(key: str) -> dict[str, str]:
    return {"X-API-Key": key}


async def _trace(db_client, key, notif_id, code=200):
    r = await db_client.get(f"/v1/log/{notif_id}/trace", headers=_h(key))
    assert r.status_code == code, r.text
    return r.json()


async def _routed_template(db_session, make_template, make_channel, **kw):
    t = make_template(**kw)
    c = make_channel(kind=ChannelKind.ui, name="ui")
    db_session.add_all([t, c])
    await db_session.flush()
    db_session.add(TemplateChannel(template_id=t.id, channel_id=c.id, severity_min=Severity.info, enabled=True))
    await db_session.commit()
    return t


async def test_unknown_and_unauthenticated(db_client, admin_key):
    await _trace(db_client, admin_key, "ntf_nope", 404)
    assert (await db_client.get("/v1/log/ntf_nope/trace")).status_code == 401


async def test_a_throttled_rule_fire_is_explained(db_client, db_session, admin_key, make_template, make_channel,
                                                  make_rule):
    t = await _routed_template(db_session, make_template, make_channel, min_repeat_min=10)
    rule = make_rule(name="door_v1", template_type=t.type, condition_expr="door.open == 1")
    db_session.add(rule)
    last = utc_now().replace(microsecond=0) - timedelta(minutes=4)
    db_session.add(ThrottleState(type=t.type, last_fired_at=last))
    await db_session.commit()
    now = utc_now().replace(microsecond=0)
    db_session.add_all([
        RuleTransition(rule_id=rule.id, at=now - timedelta(seconds=30), from_state="inactive", to_state="pending"),
        RuleTransition(rule_id=rule.id, at=now - timedelta(seconds=1), from_state="pending", to_state="firing"),
    ])
    await db_session.commit()
    view = {"id": rule.id, "name": "door_v1", "instance": "", "condition": "door.open == 1", "persist_n": 2,
            "values": {"door.open": {"value": 1, "age_sec": 3, "state": "fresh"}}}
    r = await fire(FireEnvelope(type=t.type, context={}, rule_id=rule.id, background_only=True,
                                explain_rule=view), db_session)
    await db_session.commit()
    rule.condition_expr = "door.open == 1 and door.locked == 0"      # edited afterwards
    await db_session.commit()

    tr = await _trace(db_client, admin_key, r.id)
    assert tr["recorded"] is True and tr["notes"] == []
    assert tr["summary"]["code"] == "throttled"
    assert tr["summary"]["params"]["free_at"] == (last + timedelta(minutes=10)).isoformat() + "Z"
    assert tr["rule"]["values"]["door.open"]["value"] == 1
    assert (tr["rule"]["condition"], tr["rule"]["condition_now"]) == (
        "door.open == 1", "door.open == 1 and door.locked == 0")
    assert [x["to_state"] for x in tr["rule"]["transitions"]] == ["pending", "firing"]
    assert [e["kind"] for e in tr["timeline"]] == ["rule", "rule", "fired", "decision"]
    assert tr["decision"]["routed"] == ["ui"] and tr["decision"]["channels"] == []


async def test_a_sent_alert_shows_attempts_and_the_acknowledgement(db_client, db_session, admin_key):
    now = utc_now().replace(microsecond=0)
    row = NotificationLog(id="ntf_sent", type="door", severity=Severity.warning, title="t", fired_at=now,
                          dispatched_to=["tg"], failed_channels={}, delivery_status=DeliveryStatus.sent,
                          acknowledged_at=now + timedelta(minutes=5), acknowledged_by="stefan",
                          explain={"v": 1, "routed": ["tg"], "steps": [], "channels": ["tg"]})
    db_session.add(row)
    await db_session.flush()
    d = Delivery(notification_id="ntf_sent", channel="tg", purpose="notification", state="sent", attempts=2,
                 idempotency_key="ntf_sent:tg")
    db_session.add(d)
    await db_session.flush()
    db_session.add_all([
        DeliveryAttempt(delivery_id=d.id, notification_id="ntf_sent", channel="tg", kind="alert", attempt_no=1,
                        started_at=now + timedelta(seconds=1), duration_ms=10000, outcome="timeout",
                        error="timeout calling https://api.telegram.org/bot123456:SECRET/sendMessage"),
        DeliveryAttempt(delivery_id=d.id, notification_id="ntf_sent", channel="tg", kind="alert", attempt_no=2,
                        started_at=now + timedelta(seconds=40), duration_ms=300, outcome="sent"),
    ])
    await db_session.commit()
    tr = await _trace(db_client, admin_key, "ntf_sent")
    assert tr["summary"] == {"code": "sent", "params": {"channels": ["tg"]}}
    assert [(e["kind"], e["code"]) for e in tr["timeline"]] == [
        ("fired", "fired"), ("decision", "sent"), ("attempt", "timeout"), ("attempt", "sent"),
        ("acknowledged", "acknowledged")]
    assert "SECRET" not in str(tr["attempts"])                # errors are redacted
    assert tr["deliveries"][0]["attempts"] == 2


async def test_quiet_hours_on_one_channel_show_in_a_sent_summary(db_client, db_session, admin_key):
    row = NotificationLog(
        id="ntf_quiet", type="door", severity=Severity.warning, title="t", fired_at=utc_now(),
        dispatched_to=["ui"], failed_channels={}, delivery_status=DeliveryStatus.sent,
        explain={"v": 1, "routed": ["ui", "tg"], "channels": ["ui"], "steps": [
            {"gate": "quiet_hours", "ok": True, "removed": [{"channel": "tg", "window": "22-07", "by": "channel"}]}]})
    db_session.add(row)
    await db_session.commit()
    tr = await _trace(db_client, admin_key, "ntf_quiet")
    assert tr["summary"] == {"code": "sent", "params": {"channels": ["ui"], "muted": ["tg"]}}


async def test_an_old_throttled_row_is_reconstructed(db_client, db_session, admin_key, make_template):
    t = make_template(type="door", min_repeat_min=15)
    db_session.add(t)
    now = utc_now().replace(microsecond=0)
    db_session.add_all([
        NotificationLog(id="ntf_first", type="door", severity=Severity.warning, title="t",
                        fired_at=now - timedelta(minutes=6), dispatched_to=["ui"], failed_channels={},
                        delivery_status=DeliveryStatus.sent),
        NotificationLog(id="ntf_old", type="door", severity=Severity.warning, title="t", fired_at=now,
                        dispatched_to=[], failed_channels={}, delivery_status=DeliveryStatus.suppressed,
                        suppressed_reason=SuppressedReason.throttled, vars_payload={"door": 1}),
    ])
    await db_session.commit()
    tr = await _trace(db_client, admin_key, "ntf_old")
    assert tr["recorded"] is False and tr["notes"] == ["reconstructed"] and tr["decision"] is None
    assert tr["summary"]["code"] == "throttled"
    assert tr["summary"]["params"]["last_fired_at"] == (now - timedelta(minutes=6)).isoformat() + "Z"
    assert tr["summary"]["params"]["free_at"] == (now + timedelta(minutes=9)).isoformat() + "Z"


async def test_a_token_in_a_webhook_path_never_leaves_the_trace(db_client, db_session, admin_key):
    """Readiness review RR-04: redact_url knew Telegram's /bot<token>, not a
    token in an arbitrary path (Slack /services/…), and failed_channels went
    out as stored."""
    canary = "T000/B000/CANARYSECRET"
    url = f"https://hooks.example.test/services/{canary}"
    now = utc_now().replace(microsecond=0)
    db_session.add(NotificationLog(
        id="ntf_hook", type="door", severity=Severity.warning, title="t", fired_at=now, rule_id=None,
        dispatched_to=[], failed_channels={"hook": f"500 from {url}"}, delivery_status=DeliveryStatus.failed,
        explain={"v": 1, "routed": ["hook"], "steps": [], "channels": ["hook"]}))
    await db_session.flush()
    d = Delivery(notification_id="ntf_hook", channel="hook", purpose="notification", state="failed", attempts=1,
                 idempotency_key="ntf_hook:hook", last_error=f"POST {url}: 500")
    db_session.add(d)
    await db_session.flush()
    db_session.add(DeliveryAttempt(delivery_id=d.id, notification_id="ntf_hook", channel="hook", kind="alert",
                                   attempt_no=1, started_at=now, duration_ms=5, outcome="failed",
                                   error=f"POST {url}: 500"))
    await db_session.commit()
    tr = await _trace(db_client, admin_key, "ntf_hook")
    assert "CANARYSECRET" not in str(tr)
    assert "hooks.example.test" in str(tr["summary"])           # where it went is still visible


async def test_a_decision_recorded_without_its_rule_says_the_rule_is_rebuilt(db_client, db_session, admin_key,
                                                                             make_rule):
    """Readiness review RR-08: `recorded` covered the decision, not the rule."""
    rule = make_rule(name="wide_v1", condition_expr="x > 1")
    db_session.add(rule)
    await db_session.flush()
    payload = {f"v{i}": "y" * 300 for i in range(30)}
    db_session.add(NotificationLog(
        id="ntf_norule", type="door", severity=Severity.warning, title="t", fired_at=utc_now(), rule_id=rule.id,
        dispatched_to=["ui"], failed_channels={}, delivery_status=DeliveryStatus.sent, vars_payload=payload,
        explain={"v": 1, "routed": ["ui"], "steps": [], "channels": ["ui"]}))
    await db_session.commit()
    tr = await _trace(db_client, admin_key, "ntf_norule")
    assert tr["recorded"] is True and tr["notes"] == ["rule_reconstructed"]
    assert tr["rule"]["recorded"] is False
    assert len(tr["rule"]["values"]) == 20 and tr["rule"]["values_omitted"] == 10
    assert all(len(v["value"]) == 200 for v in tr["rule"]["values"].values())
