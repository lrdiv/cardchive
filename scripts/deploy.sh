#!/usr/bin/env bash
# Test, build, install and reboot: one command from source to a running device.
#   scripts/deploy.sh [--skip-tests] [--no-reboot]
# The device is reached over ssh as $DEVICE (default: cardputer). Set
# $DEVICE_USER to force a login user; otherwise ssh picks it (~/.ssh/config). Tests run through uv (https://docs.astral.sh/uv/).
set -euo pipefail
cd "$(dirname "$0")/.."

DEVICE="${DEVICE:-cardputer}"
TARGET="${DEVICE_USER:+$DEVICE_USER@}$DEVICE"
RUN_TESTS=1 REBOOT=1
for arg in "$@"; do
    case "$arg" in
        --skip-tests) RUN_TESTS=0 ;;
        --no-reboot)  REBOOT=0 ;;
        -h|--help)    grep '^#' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "unknown option: $arg" >&2; exit 2 ;;
    esac
done

if [ "$RUN_TESTS" = 1 ]; then
    command -v uv >/dev/null || { echo "error: uv not found (brew install uv), or pass --skip-tests" >&2; exit 1; }
    echo "== test =="
    SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy uv run --extra dev python -m pytest -q
fi

echo "== build =="
rm -f dist/cardchive_*_arm64.deb
scripts/build-deb.sh
DEB=$(ls -t dist/cardchive_*_arm64.deb | head -1)
echo "built $DEB"

echo "== install on $TARGET =="
ssh -o ConnectTimeout=10 "$TARGET" true || { echo "error: can't reach $TARGET" >&2; exit 1; }
scp "$DEB" "$TARGET:/tmp/"
# -t so sudo can ask for a password if the device needs one
ssh -t "$TARGET" "sudo apt install -y --reinstall /tmp/$(basename "$DEB") && rm -f /tmp/$(basename "$DEB")"

if [ "$REBOOT" = 1 ]; then
    echo "== reboot =="
    ssh -t "$TARGET" "sudo reboot" || true   # the connection drops as it goes down
    echo "rebooting $DEVICE"
else
    echo "installed; skipped reboot"
fi
