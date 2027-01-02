#!/usr/bin/env bash
# tag_image.sh — name an already pushed digest, and check each name is it.
#
#   scripts/tag_image.sh <image>@sha256:<digest> <image>:<tag>...
#
# CI's last publishing step: the digest was built and scanned before.
set -euo pipefail
src="${1:?usage: scripts/tag_image.sh <image>@<digest> <image>:<tag>...}"; shift
for tag in "$@"; do
  docker buildx imagetools create -t "$tag" "$src"
  got="$(docker buildx imagetools inspect "$tag" --format '{{json .Manifest}}' \
    | python3 -c 'import json, sys; print(json.load(sys.stdin)["digest"])')"
  [ "$got" = "${src#*@}" ] || { echo "$tag is $got, not ${src#*@}" >&2; exit 1; }
  echo "$tag = $got"
done
