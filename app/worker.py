"""The gunicorn worker class the image runs (Dockerfile CMD).

uvicorn's worker with three of its defaults changed:
- ``server_header``: no ``server: uvicorn`` on every response — it names the
  stack to anyone who asks (review F13);
- ``proxy_headers``: X-Forwarded-For / -Proto are honoured by Klopot itself,
  from ``ALERTD_TRUSTED_PROXY_CIDRS`` (``app.forwarded``, ``utils.client_ip``),
  not by a second list in gunicorn (``forwarded_allow_ips``);
- ``timeout_graceful_shutdown``: a limit on how long a stop waits for open
  connections. Without it, a client that keeps a TLS connection open holds the
  stop until gunicorn kills the worker (30 s), and the application's own
  shutdown never runs: queued activity rows are lost, deliveries are cut off.
"""
from __future__ import annotations

from typing import Any, ClassVar

from uvicorn_worker import UvicornWorker

# Below Docker's default 10 s before SIGKILL, with room for the app's shutdown.
STOP_WAIT_SEC = 4


class KlopotWorker(UvicornWorker):  # type: ignore[misc]  # untyped base (uvicorn-worker has no stubs)
    CONFIG_KWARGS: ClassVar[dict[str, Any]] = {
        **UvicornWorker.CONFIG_KWARGS, "server_header": False, "proxy_headers": False,
        "timeout_graceful_shutdown": STOP_WAIT_SEC,
    }
