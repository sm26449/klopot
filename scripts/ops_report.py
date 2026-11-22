"""Operations report as Markdown — what should have alerted, what was sent,
what stayed undelivered (GET /v1/reports/operations, docs/API.md).

    KLOPOT_URL=http://127.0.0.1:5090 KLOPOT_API_KEY_FILE=/path/to/read.key \\
        .venv/bin/python scripts/ops_report.py [--days 7] > report.md

The key needs the ``read`` scope; give it as a file (KLOPOT_API_KEY_FILE)
or in KLOPOT_API_KEY. Prints Markdown on stdout; exits 1 if the report
shows a firing without a notification row, a failed delivery, or a section
read only in part (``truncated``), so a scheduled run can flag it.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

import httpx


def _key() -> str:
    path = os.environ.get("KLOPOT_API_KEY_FILE")
    key = Path(path).read_text().strip() if path else os.environ.get("KLOPOT_API_KEY", "")
    if not key:
        sys.exit("set KLOPOT_API_KEY_FILE (or KLOPOT_API_KEY) to a read-scoped key")
    return key


def _table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    if not rows:
        return ["(none)", ""]
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join("" if c is None else str(c).replace("|", "\\|") for c in r) + " |" for r in rows]
    return [*out, ""]


def _dur(sec: int) -> str:
    if sec < 60:
        return f"{sec} s"
    if sec < 3600:
        return f"{sec // 60} min {sec % 60:02d} s"
    return f"{sec // 3600} h {sec % 3600 // 60:02d} min"


def render(r: dict[str, Any]) -> str:
    w, e, s, u = r["window"], r["expected"], r["sent"], r["undelivered"]
    n = s["notifications"]
    lines = [f"# Klopot operations report — last {w['days']} days",
             "", f"{w['since']} → {w['until']}", ""]
    if r["notes"]:
        lines += ["> " + note for note in r["notes"]] + [""]

    lines += ["## 1. What should have alerted", "",
              f"Firing transitions: **{e['firing_transitions']}** — with a notification row "
              f"{e['with_notification']}, **without {e['without_notification']}**.", ""]
    lines += _table(["outcome", "count"], [[k, v] for k, v in e["outcomes"].items()])
    if e["missing"]:
        lines += ["Firing without a notification row:", ""]
        lines += _table(["at", "rule", "instance"], [[m["at"], m["rule"], m["instance"]] for m in e["missing"]])

    lines += ["## 2. What was sent", "",
              f"Notifications: **{n['total']}** ({n['tests']} tests); dispatch latency avg "
              f"{n['dispatch_latency_avg_ms']} ms, max {n['dispatch_latency_max_ms']} ms.", ""]
    lines += _table(["status", "count"], [[k, v] for k, v in n["by_status"].items()])
    lines += _table(["suppressed", "count"], [[k, v] for k, v in n["by_suppressed_reason"].items()])
    lines += ["Most suppressed:", ""]
    lines += _table(["type", "reason", "count"], [[t["type"], t["reason"], t["count"]] for t in n["top_suppressed"]])
    lines += _table(
        ["channel", "deliveries", "states", "retried", "attempts", "outcomes", "p95 ms", "max ms", "last error"],
        [[c["channel"], c["deliveries"], _kv(c["by_state"]), c["retried"], c["attempts"],
          _kv(c["attempt_outcomes"]), c["p95_ms"], c["max_ms"],
          f"{c['last_error']} ({c['last_error_at']})" if c["last_error"] else ""] for c in s["channels"]])

    lines += ["## 3. What stayed undelivered, or had no data", "",
              f"Failed deliveries: **{u['failed_deliveries']}** · overdue pending: {u['pending_overdue']} · "
              f"settled deliveries without an attempt row: {u['deliveries_without_attempts']}", ""]
    lines += _table(["created", "type", "channel", "purpose", "attempts", "error"],
                    [[f["created_at"], f["type"], f["channel"], f["purpose"], f["attempts"], f["error"]]
                     for f in u["failed"]])
    lines += ["Input outages (longest first):", ""]
    lines += _table(["input", "from", "to", "duration", "detail"], _outages(u["input_outages"]))
    lines += ["Rules without data (most time first):", ""]
    lines += _table(["rule", "periods", "total", "longest", "now", "reason"],
                    [[r["rule"] + (f" [{r['instance']}]" if r["instance"] else ""), r["periods"],
                      _dur(r["total_sec"]), _dur(r["longest_sec"]), "no data" if r["ongoing"] else "ok",
                      r["detail"]] for r in u["rule_no_data"]])
    return "\n".join(lines)


def _kv(d: dict[str, int]) -> str:
    return ", ".join(f"{k} {v}" for k, v in d.items())


def _outages(items: list[dict[str, Any]]) -> list[list[Any]]:
    return [[o["name"],
             o["started"] or "(before)", o["ended"] or "(ongoing)", _dur(o["duration_sec"]), o["detail"]]
            for o in items]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=int, default=7)
    args = ap.parse_args()
    url = os.environ.get("KLOPOT_URL", "http://127.0.0.1:5090").rstrip("/")
    resp = httpx.get(f"{url}/v1/reports/operations", params={"days": args.days},
                     headers={"X-API-Key": _key()}, timeout=60)
    resp.raise_for_status()
    report = resp.json()
    print(render(report))
    bad = (report["expected"]["without_notification"] or report["undelivered"]["failed_deliveries"]
           or report.get("truncated"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
