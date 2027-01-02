"""The image's vulnerability gate (scripts/scan_gate.py)."""
from __future__ import annotations

from typing import Any

import pytest

from scripts.scan_gate import report


def _match(sev: str, state: str, pkg: str = "libx", cve: str = "CVE-1") -> dict[str, Any]:
    fix = {"state": state, "versions": ["2"] if state == "fixed" else []}
    return {"vulnerability": {"id": cve, "severity": sev, "fix": fix}, "artifact": {"name": pkg, "version": "1"}}


@pytest.mark.parametrize("sev", ["Critical", "High"])
def test_a_serious_one_with_a_fix_fails(sev: str) -> None:
    assert report([_match(sev, "fixed")])[1] == 1


@pytest.mark.parametrize("match", [_match("Critical", "wont-fix"), _match("High", "not-fixed"), _match("Medium", "fixed")])
def test_no_fix_or_not_serious_passes(match: dict[str, Any]) -> None:
    assert report([match])[1] == 0


def test_one_id_with_two_severities_is_judged_per_package_in_any_order() -> None:
    low, high = _match("Medium", "unknown", "liba"), _match("High", "fixed", "libb")
    for order in ([low, high], [high, low]):
        lines, bad = report(order)
        assert bad == 1 and "High 1" in lines[0] and "Medium 0" in lines[0]
    # A fix for the low one is not a fix for the serious one.
    assert report([_match("Medium", "fixed", "liba"), _match("High", "wont-fix", "libb")])[1] == 0
