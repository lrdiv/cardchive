#!/usr/bin/env bash
# Build dist/cardchive_<version>-<revision>_arm64.deb for the CardputerZero.
# Uses dpkg-deb if it's installed, otherwise an arm64 Debian container (Docker
# or OrbStack), so nothing needs installing on a Mac.
set -euo pipefail
cd "$(dirname "$0")/.."

if command -v dpkg-deb >/dev/null 2>&1; then
    scripts/pack-deb.sh . --output-dir dist
elif command -v docker >/dev/null 2>&1; then
    docker run --rm --platform linux/arm64 -v "$PWD":/src -w /src \
        debian:bookworm-slim bash -c '
            apt-get update -qq &&
            apt-get install -y -qq --no-install-recommends dpkg-dev >/dev/null &&
            scripts/pack-deb.sh . --output-dir dist'
else
    echo "error: need dpkg-deb (brew install dpkg) or docker" >&2
    exit 1
fi
