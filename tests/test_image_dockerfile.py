"""The image's promises that a careless Dockerfile edit would break."""
from __future__ import annotations

import re
from pathlib import Path

DOCKERFILE = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text()


def test_bases_are_pinned_by_digest() -> None:
    pins = re.findall(r"^ARG \w+_IMAGE=(\S+)$", DOCKERFILE, re.M)
    assert len(pins) == 2
    assert all(re.search(r"@sha256:[0-9a-f]{64}$", p) for p in pins)


def test_runtime_stage_needs_no_shell() -> None:
    runtime = DOCKERFILE.split("FROM scratch AS runtime", 1)[1]
    for form in re.findall(r"^\s*(?:RUN|CMD|ENTRYPOINT) (.)", runtime, re.M):
        assert form == "[", "the runtime image has no shell: use the exec form"
    assert re.search(r"^USER app$", runtime, re.M)
