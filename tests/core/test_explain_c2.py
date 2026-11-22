"""Alert explanation recorded when it fires (stage C2): each gate's view,
the channels routed and kept, the rule's values (notifications_log.explain)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from app.core.dispatcher import FireEnvelope, fire
from app.core.state_cache import get_state_cache
from app.db.models import (
    ChannelKind,
    NotificationLog,
    Severity,
    Snooze,
    SnoozeScope,
    TemplateChannel,
    ThrottleState,
)
from app.utils.time import utc_now


@pytest.fixture
async def routed(db_session, make_template, make_channel):
    """A template routed to two channels: ui and tg."""
    t = make_template(min_repeat_min=0)
    ui, tg = make_channel(kind=ChannelKind.ui, name="ui"), make_channel(kind=ChannelKind.ui, name="tg")
    db_session.add_all([t, ui, tg])
    await db_session.flush()
    for c in (ui, tg):
        db_session.add(TemplateChannel(template_id=t.id, channel_id=c.id, severity_min=Severity.info, enabled=True))
    await db_session.commit()
    return t


async def _explain(db_session, notif_id: str) -> dict:
    row = await db_session.get(NotificationLog, notif_id)
    assert row is not None and row.explain is not None
    return row.explain


async def _fire(db_session, t, **kw):
    r = await fire(FireEnvelope(type=t.type, context={}, background_only=True, **kw), db_session)
    await db_session.commit()
    return r


async def test_a_sent_alert_records_its_routes_and_gates(db_session, routed):
    r = await _fire(db_session, routed)
    e = await _explain(db_session, r.id)
    assert e["v"] == 1 and sorted(e["routed"]) == ["tg", "ui"] and sorted(e["channels"]) == ["tg", "ui"]
    assert e["steps"] == []                                   # nothing in the way


async def test_throttled_says_since_when_and_until_when(db_session, routed):
    routed.min_repeat_min = 10
    last = utc_now().replace(microsecond=0) - timedelta(minutes=3)
    db_session.add(ThrottleState(type=routed.type, last_fired_at=last))
    await db_session.commit()
    r = await _fire(db_session, routed)
    assert r.suppressed_reason == "throttled"
    [step] = (await _explain(db_session, r.id))["steps"]
    assert step["gate"] == "throttle" and step["ok"] is False and step["min_repeat_min"] == 10
    assert step["last_fired_at"] == last.isoformat() + "Z"
    assert step["free_at"] == (last + timedelta(minutes=10)).isoformat() + "Z"


async def test_snoozed_names_the_snooze(db_session, routed):
    db_session.add(Snooze(scope=SnoozeScope.type, target=routed.type, until=utc_now() + timedelta(hours=1),
                          reason="maintenance"))
    await db_session.commit()
    r = await _fire(db_session, routed)
    [step] = (await _explain(db_session, r.id))["steps"]
    assert step["gate"] == "snooze" and step["snooze"]["reason"] == "maintenance"
    assert step["snooze"]["scope"] == "type" and step["snooze"]["target"] == routed.type


async def test_below_the_delivery_gate_shows_the_value(db_session, routed):
    routed.gate_variable, routed.gate_min = "sun.up", 1
    await db_session.commit()
    await get_state_cache().set("sun.up", 0, source_topic=None, source_kind="computed")
    r = await _fire(db_session, routed)
    assert r.suppressed_reason == "below_gate"
    [step] = (await _explain(db_session, r.id))["steps"]
    assert step == {"gate": "delivery_gate", "ok": False, "variable": "sun.up", "value": 0.0, "min": 1}


async def test_quiet_hours_that_remove_one_channel_are_recorded(db_session, routed):
    """G3: the alert was "sent", and the channel left out was invisible."""
    routed.quiet_hours = {"tg": "00:00-23:59"}
    await db_session.commit()
    r = await _fire(db_session, routed)
    assert r.suppressed_reason is None
    e = await _explain(db_session, r.id)
    assert e["channels"] == ["ui"]
    [step] = e["steps"]
    assert step["gate"] == "quiet_hours" and step["ok"] is True
    assert step["removed"] == [{"channel": "tg", "window": "00:00-23:59", "by": "template"}]


async def test_gated_says_which_channels_were_lost(db_session, routed):
    """G2: "gated" alone did not say why no channel was left."""
    routed.quiet_hours = {"tg": "00:00-23:59", "ui": "00:00-23:59"}
    await db_session.commit()
    r = await _fire(db_session, routed)
    assert r.suppressed_reason == "gated"
    steps = (await _explain(db_session, r.id))["steps"]
    assert [s["gate"] for s in steps] == ["quiet_hours", "channels"]
    assert {x["channel"] for x in steps[0]["removed"]} == {"tg", "ui"}


async def test_an_inhibited_fire_names_its_inhibitor(db_session, routed):
    r = await _fire(db_session, routed, inhibited_by_active="root_cause_v1")
    assert (await _explain(db_session, r.id))["inhibited_by"] == "root_cause_v1"


async def test_a_rule_fire_records_the_values_it_read(db_session, make_template, make_rule):
    """The 2026-11-21 false backup alert: var_age() was infinite because the
    value was missing — now the explanation says so."""
    from app.core.engine import RuleEngine, _RuleRuntime

    t = make_template(type="backup_degraded")
    rule = make_rule(name="backup_v1", template_type="backup_degraded",
                     condition_expr='var_age("infra.backup.ok") > 93600 OR NOT infra.backup.ok')
    db_session.add_all([t, rule])
    await db_session.commit()
    await get_state_cache().set("other", 1, source_topic=None, source_kind="mqtt")
    engine = RuleEngine()
    view = engine._explain_rule(_RuleRuntime(rule=rule))
    assert view["name"] == "backup_v1" and view["condition"].startswith("var_age")
    assert view["values"] == {"infra.backup.ok": {"state": "missing"}}
    await get_state_cache().set("infra.backup.ok", True, source_topic="t", source_kind="mqtt", stale_after_sec=60)
    view = engine._explain_rule(_RuleRuntime(rule=rule))
    assert view["values"]["infra.backup.ok"]["state"] == "fresh"
    assert view["values"]["infra.backup.ok"]["value"] is True
    r = await _fire(db_session, t, rule_id=rule.id, explain_rule=view)
    assert (await _explain(db_session, r.id))["rule"]["values"]["infra.backup.ok"]["value"] is True
