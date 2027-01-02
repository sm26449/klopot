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

docker save "$IMAGE" -o "$work/image.tar"
me=(--user "$(id -u):$(id -g)" -e HOME=/tmp -e TMPDIR=/db)
docker run --rm "${me[@]}" --network none -v "$work:/in:ro" -v "$out:/out" -v "$db:/db" "$SYFT" \
  scan docker-archive:/in/image.tar -q -o spdx-json=/out/sbom.spdx.json
rc=0
docker run --rm "${me[@]}" -v "$work:/in:ro" -v "$out:/out" -v "$db:/db" \
  -e GRYPE_DB_CACHE_DIR=/db -e GRYPE_CHECK_FOR_APP_UPDATE=false "$GRYPE" \
  docker-archive:/in/image.tar -q -o json --file /out/grype.json || rc=$?
[ "$rc" = 0 ] || { echo "grype did not run (exit $rc)" >&2; exit 2; }

python3 - "$out/grype.json" <<'PY'
import collections
import json
import sys

found = {}
for m in json.load(open(sys.argv[1]))["matches"]:
    v = m["vulnerability"]
    e = found.setdefault(v["id"], {"sev": v["severity"], "fix": set(), "pkg": set()})
    e["pkg"].add(f'{m["artifact"]["name"]} {m["artifact"]["version"]}')
    if v["fix"]["state"] == "fixed":
        e["fix"].update(v["fix"]["versions"] or ["?"])
counts = collections.Counter(e["sev"] for e in found.values())
print("distinct:", ", ".join(f"{s} {counts[s]}" for s in ("Critical", "High", "Medium", "Low", "Negligible", "Unknown")))
bad = 0
for cve, e in sorted(found.items()):
    if e["sev"] in ("Critical", "High"):
        bad += bool(e["fix"])
        fix = "FIX " + ", ".join(sorted(e["fix"])) if e["fix"] else "no fix"
        print(f'  {e["sev"]:<8} {cve:<18} {fix:<12} {", ".join(sorted(e["pkg"]))}')
print(f"{bad} CRITICAL/HIGH with a fix" + (" — update the pinned bases or the lock (KLOPOT-CVE.md)" if bad else ""))
sys.exit(1 if bad else 0)
PY
