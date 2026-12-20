#!/usr/bin/env bash
# Install dist/cardchive_*.deb in a clean arm64 Debian container and verify it.
#   scripts/test-deb.sh [debian-release]     # default: bookworm
set -euo pipefail
cd "$(dirname "$0")/.."
ls dist/cardchive_*_arm64.deb >/dev/null 2>&1 || { echo "no .deb in dist/: run scripts/build-deb.sh first" >&2; exit 1; }
docker run --rm --platform linux/arm64 -v "$PWD":/src:ro "debian:${1:-bookworm}-slim" \
    bash /src/scripts/container-check.sh
