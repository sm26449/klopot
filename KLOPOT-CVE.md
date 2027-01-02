# Known vulnerabilities in the Klopot image

What a scan of `ghcr.io/sm26449/klopot` finds, before and after 1.2.1, and why
each remaining HIGH stays. Scanned on 2027-01-02 with Grype v0.122.1, database
built 2027-01-02 06:18 UTC, linux/amd64. Repeat it with
`scripts/scan_image.sh <image>`.

## Before and after

Each CVE is counted once, however many packages it touches.

| Severity | 1.2.0 | 1.2.1 |
|----------|------:|------:|
| CRITICAL | 4 | **0** |
| HIGH | 46 | **6** |
| — of these, with a fix | 6 | **0** |
| MEDIUM | 135 | 20 |
| LOW | 19 | 6 |
| Negligible | 46 | 10 |
| Unknown | 17 | 0 |
| Compressed size | 81 MB | 53 MB |

None of the remaining ones is on the known-exploited list in Grype's database.
Nothing was found at CRITICAL or HIGH in Klopot, CPython or the Python packages.

## The remaining HIGH

All six are in Debian 13, which marks them *won't fix* for this release. The
library is loaded in every case; we know of no path in Klopot that reaches the
vulnerable call.

| CVE | Library | What it takes | Why it stays |
|-----|---------|---------------|--------------|
| CVE-2026-102010 | libstdc++6 | `erase_if` on a C++ priority queue | Internal to a C++ extension; no known path from the network |
| CVE-2026-95619 | libstdc++6 | An integer overflow in the aligned `operator new`, with a huge size | As above; request bodies are capped (`ALERTD_MAX_REQUEST_BYTES`) |
| CVE-2026-120664 | libssl3 | A TLS verify callback that accepts invalid certificates | Klopot installs no such callback and never turns verification off |
| CVE-2026-72896 | libssl3 | CCM encryption with parameters set after the key | Klopot does not use CCM; Web Push uses GCM, in `cryptography`'s own OpenSSL |
| CVE-2026-146837 | libc6 | Control of `LANG` in the environment of a program calling `catopen` | Local only; the operator sets the environment, and Klopot does not call it |
| CVE-2026-146838 | libc6 | Text converted to the CP1255 / CP1258 locale charset | Local only; the image runs in `C.UTF-8` and has no such locale |

These are judgements from the CVE descriptions, the libraries the process has
loaded and a search of the code — not exploitation attempts.

**Not covered by the scan:** libraries compiled into Python wheels. The main one
is the OpenSSL inside `cryptography` (4.0.3); it moves with `requirements.lock`.

## How the image got here

Measured as complete Klopot images with the same locked dependencies:

| Base | CRITICAL | HIGH | with a fix | Compressed |
|------|---------:|-----:|-----------:|-----------:|
| Debian 12 slim, `apt-get upgrade` | 4 | 40 | 0 | 81 MB |
| Debian 13 slim, `apt-get upgrade` | 2 | 23 | 0 | 79 MB |
| **Distroless Debian 13 + CPython 3.12 (chosen)** | **0** | **6** | **0** | **53 MB** |

Two bases were ruled out after scanning them alone: distroless `python3-debian13`
(1 CRITICAL, 34 HIGH; Python 3.13, with sqlite, krb5 and ncurses) and the free
Chainguard Python (0 CRITICAL, 2 HIGH; only the newest Python, 3.15 at the time).

The image has no shell, package manager, pip, perl, util-linux, PAM, krb5 or
sqlite, and no setuid file. From Debian it adds only libbz2, libffi and liblzma
to the base; their package records are kept, so a scanner sees them.

## Keeping it this way

- CI scans every build and fails on a CRITICAL or HIGH that has a fix. A release
  is built once, scanned by digest, and that same digest then gets its tags.
- To take a fix: move the digests at the top of the `Dockerfile`
  (`docker buildx imagetools inspect <tag>` prints the current one), or run
  `scripts/lock_deps.sh --upgrade` for a Python package; then build, test, scan
  and update this file.
- The published image carries its SBOM (SPDX) and its provenance:

  ```bash
  docker buildx imagetools inspect ghcr.io/sm26449/klopot:v1.2.1 --format '{{ json .SBOM }}'
  gh attestation verify oci://ghcr.io/sm26449/klopot:v1.2.1 --repo sm26449/klopot
  ```
