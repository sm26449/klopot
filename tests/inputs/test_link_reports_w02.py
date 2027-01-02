"""W-02 (week audit 2026-11-21): an input outage is recorded when it happens.

The input manager used to sample each adapter's health once per scheduler tick
(15 s), so an MQTT drop that reconnected within a second never reached
``system_events``. Adapters now report their link themselves; the tick stays
as a safety net, and both go through one recorder, so nothing is doubled.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import aiomqtt
from sqlalchemy import select

from app.core.activity import get_activity_writer
from app.core.manager import InputManager, _fmt_duration
from app.db.models import SystemEvent
from app.inputs.http_poll import HTTPPollInput
from app.inputs.mqtt import MQTTSubscriber


async def _noop(topic, payload, source_kind):  # pragma: no cover - not called here
    ...


async def _events(db_session):
    await get_activity_writer().flush()
    rows = (await db_session.execute(select(SystemEvent).order_by(SystemEvent.id))).scalars()
    return [(e.source_name, e.event, e.source_id, e.detail) for e in rows]


class _Healthy:
    def health(self):
        return {"connected": True, "error": None}


async def test_an_outage_between_two_ticks_is_recorded_once(db_session):
    mgr = InputManager()
    mgr._adapters = {"broker": _Healthy()}
    mgr._note_input_transitions()                 # healthy at first sight → nothing
    report = mgr._link_callback(7)
    report("broker", False, "MqttError")          # the adapter, the moment it drops
    report("broker", False, "MqttError")          # a retry that fails the same way
    report("broker", True, None)                  # reconnected before the next tick
    mgr._note_input_transitions()                 # the tick sees healthy: nothing new
    events = await _events(db_session)
    assert [(n, e, sid) for n, e, sid, _ in events] == [
        ("broker", "error", 7), ("broker", "recovered", 7),
    ]
    assert events[0][3] == "MqttError"
    assert events[1][3].startswith("down ") and events[1][3].endswith("(MqttError)")


def test_duration_wording():
    assert _fmt_duration(0.4) == "0 s"
    assert _fmt_duration(12) == "12 s"
    assert _fmt_duration(245) == "4 min 05 s"
    assert _fmt_duration(7380) == "2 h 03 min"


async def test_http_poll_reports_each_change():
    seen: list[tuple[str, bool, str | None]] = []
    a = HTTPPollInput(name="poll", config={"url": "https://up/x"}, on_value=_noop)
    a.on_link_change = lambda *args: seen.append(args)

    class _Resp:
        def __init__(self, status):
            self.status_code, self.text, self.headers = status, "ok", {}

    with patch("app.inputs.http_poll.safe_request", AsyncMock(return_value=_Resp(503))):
        await a._poll_once("https://up/x", "GET", {}, None, 5.0)
    with patch("app.inputs.http_poll.safe_request", AsyncMock(return_value=_Resp(200))):
        await a._poll_once("https://up/x", "GET", {}, None, 5.0)
    assert seen == [("poll", False, "HTTP 503"), ("poll", True, None)]


async def test_mqtt_reports_the_drop_and_the_reconnect(monkeypatch):
    seen: list[tuple[str, bool, str | None]] = []
    a = MQTTSubscriber(name="broker", config={"host": "localhost"}, on_value=_noop)
    a.on_link_change = lambda *args: seen.append(args)
    attempts = {"n": 0}

    class _Client:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise aiomqtt.MqttError("connection lost")
            return self

        async def __aexit__(self, *exc):
            return False

        async def subscribe(self, topic, qos=0):
            return None

        @property
        def messages(self):
            async def gen():
                a._stop_evt.set()          # one connect, then leave _run
                return
                yield  # pragma: no cover
            return gen()

    monkeypatch.setattr("app.inputs.mqtt.aiomqtt.Client", _Client)
    await a._run()                          # fails once, waits the 1 s backoff, connects
    assert seen == [("broker", False, "MqttError"), ("broker", True, None)]


async def test_an_adapter_started_by_the_manager_reports_to_it():
    mgr = InputManager()
    report = mgr._link_callback(3)
    a = HTTPPollInput(name="poll", config={"url": "https://up/x"}, on_value=_noop)
    a.input_id, a.on_link_change = 3, report
    a._report_link(False, "HTTP 500")
    assert mgr._input_state["poll"] == (False, "HTTP 500")
