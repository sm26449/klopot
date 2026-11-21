"""requirements.lock still matches pyproject.toml's runtime dependencies.

    .venv/bin/python scripts/check_lock.py            # exit 1 on drift (check.sh)
    .venv/bin/python scripts/check_lock.py --digest   # print the digest (lock_deps.sh)

The lock records a digest of [project].dependencies; when the list changes,
the lock is stale until `scripts/lock_deps.sh` is run again. Each direct
dependency must also be pinned (`==`) and hashed in the lock.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "requirements.lock"


def dependencies() -> list[str]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    return list(data["project"]["dependencies"])


def digest(deps: list[str]) -> str:
    return hashlib.sha256(json.dumps(sorted(deps)).encode()).hexdigest()


def _name(spec: str) -> str:
    return re.split(r"[\s<>=!~;\[]", spec, maxsplit=1)[0].lower().replace("_", "-")


def problems() -> list[str]:
    if not LOCK.exists():
        return ["requirements.lock is missing: run scripts/lock_deps.sh"]
    text = LOCK.read_text()
    found = re.search(r"^# pyproject-dependencies-sha256: ([0-9a-f]{64})$", text, re.M)
    out = []
    if not found or found.group(1) != digest(dependencies()):
        out.append("pyproject.toml dependencies changed since requirements.lock was made: run scripts/lock_deps.sh")
    pinned = {m.group(1).lower().replace("_", "-") for m in re.finditer(r"^([A-Za-z0-9_.-]+)==\S+ \\$", text, re.M)}
    for dep in dependencies():
        if _name(dep) not in pinned:
            out.append(f"{_name(dep)} is not pinned in requirements.lock")
    if "--hash=sha256:" not in text:
        out.append("requirements.lock has no hashes")
    return out


def main() -> int:
    if sys.argv[1:] == ["--digest"]:
        print(digest(dependencies()))
        return 0
    issues = problems()
    for issue in issues:
        print(issue, file=sys.stderr)
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
