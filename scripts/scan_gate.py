"""The verdict of scripts/scan_image.sh: reads a Grype JSON report, prints the
CRITICAL and HIGH findings, exits 1 when one of them has a fix.

Every match is judged on its own severity and fix. The same CVE can come with
other values for another package, so nothing is decided on a merged entry.
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path
from typing import Any

ORDER = ["Unknown", "Negligible", "Low", "Medium", "High", "Critical"]
GATED = {"High", "Critical"}


def fixable(match: dict[str, Any]) -> bool:
    return match["vulnerability"]["fix"]["state"] == "fixed"


def severity(match: dict[str, Any]) -> str:
    found = str(match["vulnerability"]["severity"])
    return found if found in ORDER else "Unknown"


def report(matches: list[dict[str, Any]]) -> tuple[list[str], int]:
    """The lines to print, and how many distinct gated CVEs have a fix."""
    worst: dict[str, str] = {}
    for m in matches:
        cve = m["vulnerability"]["id"]
        worst[cve] = max(worst.get(cve, "Unknown"), severity(m), key=ORDER.index)
    counts = collections.Counter(worst.values())
    lines = ["distinct: " + ", ".join(f"{s} {counts[s]}" for s in reversed(ORDER))]
    gated = [m for m in matches if severity(m) in GATED]
    rows = set()
    for m in gated:
        v = m["vulnerability"]
        fix = "FIX " + ", ".join(v["fix"]["versions"] or ["?"]) if fixable(m) else "no fix"
        rows.add(f'  {severity(m):<8} {v["id"]:<18} {fix:<12} {m["artifact"]["name"]} {m["artifact"]["version"]}')
    bad = len({m["vulnerability"]["id"] for m in gated if fixable(m)})
    hint = " - update the pinned bases or the lock (KLOPOT-CVE.md)" if bad else ""
    return [*lines, *sorted(rows), f"{bad} CRITICAL/HIGH with a fix{hint}"], bad


def main() -> int:
    lines, bad = report(json.loads(Path(sys.argv[1]).read_text())["matches"])
    print("\n".join(lines))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
