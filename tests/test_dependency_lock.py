"""requirements.lock is what the image installs (Dockerfile, --require-hashes);
it must match pyproject.toml's runtime dependencies (stage C5, week audit
2026-11-21). Regenerate with scripts/lock_deps.sh."""
from __future__ import annotations

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "check_lock", Path(__file__).resolve().parents[1] / "scripts" / "check_lock.py")
assert _SPEC and _SPEC.loader
check_lock = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(check_lock)


def test_the_lock_matches_pyproject():
    assert check_lock.problems() == []


def test_a_changed_dependency_list_is_drift(monkeypatch):
    deps = check_lock.dependencies()
    monkeypatch.setattr(check_lock, "dependencies", lambda: [*deps, "left-pad>=1"])
    issues = check_lock.problems()
    assert any("run scripts/lock_deps.sh" in i for i in issues)
    assert any("left-pad is not pinned" in i for i in issues)


def test_the_image_installs_from_the_lock_with_hashes():
    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text()
    assert "--require-hashes -r requirements.lock" in dockerfile
    assert "--no-deps -e ." in dockerfile
