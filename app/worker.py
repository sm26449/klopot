"""The gunicorn worker class the image runs (Dockerfile CMD).

uvicorn's worker, without the ``Server`` header that names the stack, and with
a limit on how long a stop waits for open connections. Without that limit, a client that keeps a TLS connection open holds the stop until
gunicorn kills the worker (30 s), and the application's own shutdown never
runs: queued activity rows are lost, the engine and deliveries are cut off.
"""
from __future__ import annotations

import warnings
from typing import Any, ClassVar

with warnings.catch_warnings():
    # Deprecated in favour of the uvicorn-worker package, which 1.3 uses; a
    # patch release adds no dependency.
    warnings.simplefilter("ignore", DeprecationWarning)
    from uvicorn.workers import UvicornWorker

# Below Docker's default 10 s before SIGKILL, with room for the app's shutdown.
STOP_WAIT_SEC = 4


class KlopotWorker(UvicornWorker):
    CONFIG_KWARGS: ClassVar[dict[str, Any]] = {  # type: ignore[misc]
        **UvicornWorker.CONFIG_KWARGS, "server_header": False, "timeout_graceful_shutdown": STOP_WAIT_SEC,
    }
