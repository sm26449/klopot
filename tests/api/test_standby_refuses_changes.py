"""A standby instance refuses configuration changes (independent review
2026-11-22, CW-01).

The active instance holds inputs, variables and rules in memory and reloads
them only for a change made through itself. Sent to a standby, the change was
written, then reloaded — and its input adapters started — on the standby,
while the active instance kept running the old configuration.
"""
from __future__ import annotations

import pytest

from app.core import instance_lock
from app.core.instance_lock import InstanceLock
from app.core.manager import get_manager

STANDBY = "another instance holds klopot:active:alertd (connection 7)"


def _h(key: str) -> dict[str, str]:
    return {"X-API-Key": key}


@pytest.fixture
def standby(monkeypatch):
    lock = InstanceLock()
    lock.held, lock.detail = False, STANDBY
    monkeypatch.setattr(instance_lock, "_lock", lock)
    return lock


@pytest.mark.parametrize("method,path,body", [
    ("post", "/v1/inputs", {"name": "hook", "kind": "webhook", "config": {"auth_token": "t" * 40}}),
    ("patch", "/v1/inputs/1", {"enabled": False}),
    ("post", "/v1/variables", {"name": "x", "source": "constant", "config": {"value": 1}}),
    ("post", "/v1/rules", {"name": "r", "template_type": "t", "condition_expr": "x > 1"}),
    ("post", "/v1/config/import", {}),
    ("post", "/v1/packs/apply", {}),
    ("post", "/v1/incidents/inc_x/resolve", {"reason": "done"}),
])
async def test_a_change_sent_to_a_standby_is_refused(db_client, admin_key, standby, method, path, body):
    r = await getattr(db_client, method)(path, headers=_h(admin_key), json=body)
    assert r.status_code == 503, r.text
    assert r.json()["detail"]["code"] == "instance_standby"
    assert STANDBY in r.json()["detail"]["message"]


async def test_reads_stay_open_on_a_standby(db_client, admin_key, standby):
    for path in ("/v1/inputs", "/v1/variables", "/v1/rules", "/v1/config/export"):
        assert (await db_client.get(path, headers=_h(admin_key))).status_code == 200, path


async def test_an_active_instance_takes_changes(db_client, admin_key, monkeypatch):
    lock = InstanceLock()
    lock.held = True
    monkeypatch.setattr(instance_lock, "_lock", lock)
    r = await db_client.post("/v1/inputs", headers=_h(admin_key), json={
        "name": "hook", "kind": "webhook", "config": {"auth_token": "t" * 40}})
    assert r.status_code == 201, r.text


async def test_a_standby_does_not_start_inputs_on_reload(db_client, admin_key, monkeypatch):
    r = await db_client.post("/v1/inputs", headers=_h(admin_key), json={
        "name": "hook", "kind": "webhook", "config": {"auth_token": "t" * 40}})
    assert r.status_code == 201
    mgr = get_manager()
    await mgr.force_restart("hook")        # on an active process: built and started
    assert "hook" in mgr._adapters
    await mgr._adapters.pop("hook").stop()
    lock = InstanceLock()
    lock.held, lock.detail = False, STANDBY
    monkeypatch.setattr(instance_lock, "_lock", lock)
    await mgr.reload()                     # a standby: nothing is started
    assert "hook" not in mgr._adapters
