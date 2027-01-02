#!/usr/bin/env bash
# scan_image.sh — vulnerability gate and SBOM for a built image.
#
#   scripts/scan_image.sh <image> [report-dir]
#
# Fails when the image has a CRITICAL or HIGH vulnerability that has a fix.
# Those without one are listed and documented in KLOPOT-CVE.md. Writes
# grype.json and sbom.spdx.json into report-dir (default: a temp dir). The
# scanners are pinned by digest; the vulnerability database is always current
# (GRYPE_DB_DIR keeps it between runs). Needs: docker.
set -euo pipefail

GRYPE="anchore/grype:v0.122.1@sha256:661583704a253c0448ed63998b5ea2cd9d5a76ee71eedc4aed439b8ce3e93a1c"
SYFT="anchore/syft@sha256:1be4f32a53fdf0e20751603b88a26853044648089a017cc5cad7f5778a9fda03"

IMAGE="${1:?usage: scripts/scan_image.sh <image> [report-dir]}"
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
out="${2:-$work/out}"; db="${GRYPE_DB_DIR:-$work/db}"
mkdir -p "$out" "$db"; out="$(cd "$out" && pwd)"; db="$(cd "$db" && pwd)"

docker image inspect "$IMAGE" >/dev/null 2>&1 || docker pull -q "$IMAGE" >/dev/null
docker save "$IMAGE" -o "$work/image.tar"
me=(--user "$(id -u):$(id -g)" -e HOME=/tmp -e TMPDIR=/db)
docker run --rm "${me[@]}" --network none -v "$work:/in:ro" -v "$out:/out" -v "$db:/db" "$SYFT" \
  scan docker-archive:/in/image.tar -q -o spdx-json=/out/sbom.spdx.json
rc=0
docker run --rm "${me[@]}" -v "$work:/in:ro" -v "$out:/out" -v "$db:/db" \
  -e GRYPE_DB_CACHE_DIR=/db -e GRYPE_CHECK_FOR_APP_UPDATE=false "$GRYPE" \
  docker-archive:/in/image.tar -q -o json --file /out/grype.json || rc=$?
[ "$rc" = 0 ] || { echo "grype did not run (exit $rc)" >&2; exit 2; }

python3 "$(dirname "$0")/scan_gate.py" "$out/grype.json"
