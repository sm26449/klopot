# syntax=docker/dockerfile:1.7
# alertd — multi-stage build, shell-less runtime
#
# Stage 1 (builder): the locked dependencies in a virtual env.
# Stage 2 (rootfs):  the official CPython trimmed to what Klopot loads, plus
#                    the few system libraries the distroless base lacks.
# Stage 3 (runtime): distroless (no shell, no package manager, no perl,
#                    util-linux, PAM, krb5 or sqlite) + the two above.
#
# The bases are pinned by digest; the tag is there for the reader. Moving a
# pin is a deliberate commit — KLOPOT-CVE.md says when and how.
ARG PYTHON_IMAGE=python:3.12-slim-trixie@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
ARG RUNTIME_IMAGE=gcr.io/distroless/cc-debian13:nonroot@sha256:147226966a55b5d45e282d5c504872f2b0abcc2ef2a3a7eba44f8e175f872bdd

# ───────────────────────── Stage 1: builder ─────────────────────────
FROM ${PYTHON_IMAGE} AS builder

# uv: fast Python package installer (drop-in pip replacement). Installed
# from PyPI rather than COPY --from=ghcr.io/astral-sh/uv — a stale GHCR
# login on the build host made that pull fail with "denied" (2026-09-09)
# and the image could not be rebuilt locally at all.
RUN pip install --no-cache-dir uv==0.5.4

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build

# Install deps first (cached layer). Exact versions + hashes from
# requirements.lock (scripts/lock_deps.sh): two builds of one commit get the
# same packages, and a tampered download fails the hash check. The project
# itself is then installed without resolving anything again.
COPY pyproject.toml requirements.lock ./
RUN uv venv /opt/venv \
    && . /opt/venv/bin/activate \
    && uv pip install --no-cache --require-hashes -r requirements.lock \
    && uv pip install --no-cache --no-deps -e .

# ───────────────────────── Stage 2: rootfs ──────────────────────────
FROM ${RUNTIME_IMAGE} AS base

FROM ${PYTHON_IMAGE} AS rootfs
COPY --from=base /etc/passwd /etc/group /base-etc/
RUN set -eu; \
    # Fixed packages published after the base image was built. \
    apt-get update -qq; apt-get upgrade -y -qq >/dev/null; \
    lib="$(dirname "$(ldconfig -p | awk '/libffi\.so\.8 /{print $NF; exit}')")"; lib="/usr${lib#/usr}"; \
    mkdir -p "/rootfs$lib" /rootfs/var/lib/dpkg/status.d /rootfs/usr/local/bin \
             /rootfs/usr/local/lib /rootfs/usr/lib /rootfs/etc/ssl /rootfs/home/app; \
    # System libraries the interpreter loads and the base does not have. The \
    # dpkg record goes along, so that a scanner sees (and reports) them. \
    for p in libbz2-1.0 libffi8 liblzma5; do \
        dpkg -L "$p" | grep -E '/lib[^/]*\.so\.[0-9.]+$' | while read -r f; do \
            cp -a "$f" "/rootfs$lib/"; done; \
        dpkg-query -s "$p" > "/rootfs/var/lib/dpkg/status.d/$p"; \
    done; \
    # CPython without pip, the tests, Tk and the modules whose libraries are \
    # left out (sqlite3, dbm, curses, readline, crypt, and _uuid: only \
    # uuid1() uses it, and uuid.py has its own fallback). \
    cp -a /usr/local/bin/python /usr/local/bin/python3 /usr/local/bin/python3.12 /rootfs/usr/local/bin/; \
    cp -a /usr/local/lib/libpython3*.so* /usr/local/lib/python3.12 /rootfs/usr/local/lib/; \
    cd /rootfs/usr/local/lib/python3.12; \
    rm -rf site-packages/* config-3.12-* ensurepip idlelib lib2to3 tkinter turtledemo turtle.py \
           sqlite3 dbm curses crypt.py pydoc_data; \
    cd lib-dynload; \
    rm -f _sqlite3.* _uuid.* _dbm.* _gdbm.* _curses*.so readline.* _crypt.* _tkinter.* _ctypes_test.* \
          _test*.so _xxtestfuzz.* xxlimited*.so xxsubtype.* ossaudiodev.*; \
    # OpenSSL finds its configuration and the CA bundle where Debian puts them. \
    cp -a /usr/lib/ssl /rootfs/usr/lib/; rm -rf /rootfs/usr/lib/ssl/misc; \
    cp -a /etc/ssl/openssl.cnf /rootfs/etc/ssl/; \
    # The same user as before: app, 1000:1000. \
    cp /base-etc/passwd /base-etc/group /rootfs/etc/; \
    echo 'app:x:1000:1000::/home/app:/sbin/nologin' >> /rootfs/etc/passwd; \
    echo 'app:x:1000:' >> /rootfs/etc/group; \
    chown 1000:1000 /rootfs/home/app

# ───────────────────────── Stage 3: runtime ─────────────────────────
# From scratch + the base's files rather than FROM the base: distroless sets
# SSL_CERT_FILE, which would silently move httpx from certifi to the system
# bundle, and a variable cannot be unset in a child image.
FROM scratch AS runtime
COPY --from=base / /
COPY --from=rootfs /rootfs/ /

ENV PATH="/opt/venv/bin:/usr/local/bin:/usr/bin:/bin" \
    LANG=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Root-owned, world-readable: the process cannot rewrite its own code, and any
# UID the operator picks (docker run --user) can read it.
COPY --from=builder /opt/venv /opt/venv

WORKDIR /app

# Copy app source (after venv so that source changes don't bust the deps layer)
COPY app/ ./app/
COPY scripts/ ./scripts/
COPY alembic/ ./alembic/
COPY alembic.ini pyproject.toml ./

# The libraries left out above are really not needed: everything Klopot loads
# at runtime imports here, or the build fails.
RUN ["/opt/venv/bin/python", "scripts/image_selfcheck.py"]

USER app

EXPOSE 5090

# Healthcheck — Docker probes the readiness endpoint, which returns 503 when
# an essential component (DB, rule engine, delivery worker) is down, instead
# of /v1/health which always returns 200 with the status only in the body (F32).
# Exec form: the image has no shell.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:5090/v1/health/ready', timeout=3).status==200 else 1)"]

# Production server: gunicorn with a SINGLE uvicorn worker.
# alertd is single-process by design (audit R12): each process owns the rule
# engine, input adapters, state cache and delivery worker, with no shared
# leadership / cache invalidation / delivery claims across processes. Do NOT
# raise --workers or run multiple replicas — that would double-fire rules and
# double-send notifications. See docs/DEPLOY.md.
CMD ["gunicorn", "app.main:app", \
     "--worker-class", "app.worker.KlopotWorker", \
     "--workers", "1", \
     "--bind", "0.0.0.0:5090", \
     "--access-logfile", "-", \
     "--error-logfile", "-", \
     "--log-level", "info"]
