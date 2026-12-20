#!/usr/bin/env bash
# Runs INSIDE a clean arm64 Debian container (see scripts/test-deb.sh):
# install the .deb, check the launcher entry, run the app headless as a normal
# user, run the test-suite against Debian's own pygame, then remove the package.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive PYTHONDONTWRITEBYTECODE=1
APPL=/usr/share/APPLaunch
LOG=/tmp/cardchive-1000.log   # the launcher logs per uid; pi is 1000
ok()   { printf '  ok   %s\n' "$*"; }
fail() { printf '  FAIL %s\n' "$*"; exit 1; }

. /etc/os-release; echo "== $PRETTY_NAME ($(uname -m)) =="
apt-get update -qq
# A desktop user like the device's "pi", created first so postinst's group step runs.
useradd -m -u 1000 pi

echo "== install =="
apt-get install -y -qq --no-install-recommends /src/dist/cardchive_*_arm64.deb >/dev/null
dpkg -s cardchive | grep -E '^(Status|Version|Depends):'
for c in python3 mpv; do command -v $c >/dev/null && ok "$c installed ($(command -v $c))" || fail "$c missing"; done
python3 -c "import pygame, requests, sys; print('  ok   python', sys.version.split()[0], '| pygame', pygame.version.ver, '| requests', requests.__version__)" 2>&1 | grep -v -E "^pygame |Hello"

echo "== launcher entry =="
D=$APPL/applications/cardchive.desktop
[ -f "$D" ] && ok "$D exists" || fail "no .desktop"
sed 's/^/       /' "$D"
exec_path=$(sed -n 's/^Exec=//p' "$D"); icon=$(sed -n 's/^Icon=//p' "$D")
[ -x "$exec_path" ] && ok "Exec target is executable: $exec_path" || fail "Exec target missing/not executable"
[ -f "$APPL/$icon" ] && ok "Icon resolves: $APPL/$icon" || fail "icon missing: $icon"
sh -n "$exec_path" && ok "launcher is valid sh"
ls $APPL/apps/cardchive/cardchive/__pycache__ >/dev/null 2>&1 && ok "byte-code compiled by postinst" || fail "no __pycache__ (postinst compileall)"
id -nG pi | tr ' ' '\n' | grep -qx video && ok "pi is in the video group" || echo "  note pi not in video group (group may not exist here)"

echo "== run headless as an unprivileged user =="
set +e
runuser -u pi -- env SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy HOME=/home/pi \
    timeout 6 "$exec_path"
rc=$?
set -e
[ "$rc" = 124 ] && ok "app was still running when the 6s timeout hit (healthy)" || { cat "$LOG"; fail "app exited early, rc=$rc"; }
grep -q "cardchive launch" "$LOG" && ok "launcher wrote its log" || fail "no launch line in log"
grep -qi traceback "$LOG" && { cat "$LOG"; fail "traceback in log"; } || ok "no traceback in log"
sed 's/^/       /' "$LOG"

echo "== driver selection =="
# no Wayland socket, no /dev/dri here => the launcher must refuse to start
set +e
runuser -u pi -- env -u SDL_VIDEODRIVER SDL_AUDIODRIVER=dummy timeout 3 "$exec_path" 2>/dev/null
rc=$?
set -e
[ "$rc" = 1 ] && grep -q "no display" "$LOG" && ok "exits with an error when there is no display" || fail "rc=$rc: $(cat "$LOG")"
command -v setpriv >/dev/null && setpriv --pdeathsig KILL -- true && ok "setpriv can tie mpv to the app" || fail "setpriv --pdeathsig unavailable"
# a fake Wayland socket must be preferred
mkdir -p /run/user/1000 && chown pi /run/user/1000
runuser -u pi -- python3 -c "import socket; s=socket.socket(socket.AF_UNIX); s.bind('/run/user/1000/wayland-0'); import time; time.sleep(4)" &
sleep 1
runuser -u pi -- env -u SDL_VIDEODRIVER SDL_AUDIODRIVER=dummy timeout 2 "$exec_path" || true
grep -q "driver=wayland" "$LOG" && ok "prefers wayland when a socket exists" || fail "wayland not selected: $(grep driver= "$LOG")"
wait || true

echo "== test-suite against Debian's pygame =="
apt-get install -y -qq --no-install-recommends python3-pytest >/dev/null
cd /src && SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy python3 -m pytest -q -p no:cacheprovider tests 2>&1 | tail -4

echo "== remove =="
apt-get remove -y -qq cardchive >/dev/null
[ ! -e $APPL/applications/cardchive.desktop ] && ok ".desktop removed" || fail ".desktop still there"
[ ! -e $APPL/apps/cardchive ] && ok "app dir removed (no leftover __pycache__)" || { find $APPL/apps/cardchive | head; fail "leftovers"; }
echo "== ALL CHECKS PASSED on $PRETTY_NAME =="
