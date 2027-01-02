"""Build-time check of the runtime image (Dockerfile, last stage).

The image carries a trimmed CPython and only the system libraries Klopot
loads. This imports every module of the app and every installed package's
compiled extension, so that a missing library fails the build, not a request.
"""
from __future__ import annotations

import ctypes
import importlib
import os
import pkgutil
import shutil
import ssl
import subprocess
import sys
import sysconfig
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("ALERTD_DATABASE_URL", "mysql+aiomysql://check:check@127.0.0.1/check")


def main() -> int:
    failed: list[str] = []
    # Every shared object left in the image resolves its libraries.
    roots = [Path(sysconfig.get_path("stdlib")) / "lib-dynload", Path(sysconfig.get_path("platlib"))]
    importlib.import_module("app.main")
    for root in roots:
        for lib in root.rglob("*.so*"):
            try:
                ctypes.CDLL(str(lib))
            except OSError as exc:
                failed.append(f"{lib}: {exc}")
    import app

    for mod in pkgutil.walk_packages(app.__path__, "app."):
        try:
            importlib.import_module(mod.name)
        except Exception as exc:
            failed.append(f"{mod.name}: {exc!r}")
    for name in ("gunicorn.app.wsgiapp", "app.worker", "alembic.config", "uvloop", "httptools"):
        importlib.import_module(name)
    ZoneInfo("Europe/Bucharest")
    if not ssl.create_default_context().get_ca_certs():
        failed.append("no CA certificates in the default TLS context")
    # Derived images rely on both: a launcher that starts with
    # #!/usr/local/bin/python, and "python" found by name in the venv.
    if subprocess.run(["/usr/local/bin/python", "-c", "import json, ssl, urllib.request"]).returncode:
        failed.append("/usr/local/bin/python does not run")
    if shutil.which("python") != "/opt/venv/bin/python":
        failed.append(f"python on PATH is {shutil.which('python')}, not the venv's")
    for line in failed:
        print(line, file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
