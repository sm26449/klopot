"""The image's gunicorn worker: a stop does not wait for clients forever."""
from __future__ import annotations

from pathlib import Path

from app.worker import STOP_WAIT_SEC, KlopotWorker


def test_the_image_runs_the_worker_with_a_bounded_stop() -> None:
    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text()
    assert '"--worker-class", "app.worker.KlopotWorker"' in dockerfile
    assert KlopotWorker.CONFIG_KWARGS["timeout_graceful_shutdown"] == STOP_WAIT_SEC
    assert STOP_WAIT_SEC < 10  # docker stop sends SIGKILL after 10 s
    assert KlopotWorker.CONFIG_KWARGS["loop"] == "auto"  # uvicorn's own settings stay
