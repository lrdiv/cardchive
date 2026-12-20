#!/bin/sh
# Cardchive launcher, installed as /usr/share/APPLaunch/bin/cardchive.
#
# APPLaunch fork+execs this as the desktop user with no TTY and does not
# capture output, so everything goes to a log file. It picks an SDL video
# driver the same way the official SDL2 example does: the CM0 runs a Wayland
# compositor that owns the display, and KMSDRM can't take it over while
# Wayland is up.
APP_DIR="${CARDCHIVE_APP_DIR:-/usr/share/APPLaunch/apps/cardchive}"
DRI_DIR="${CARDCHIVE_DRI_DIR:-/dev/dri}"

# One log per user, so a file left by another user can't get in the way. The
# write test runs in a subshell: a failed redirect on `:` exits dash outright.
LOG="${CARDCHIVE_LOG:-/tmp/cardchive-$(id -u 2>/dev/null || echo unknown).log}"
( : >"$LOG" ) 2>/dev/null || LOG=/dev/null

# XDG_RUNTIME_DIR: needed to find the Wayland socket (and the audio server).
if [ -z "${XDG_RUNTIME_DIR:-}" ]; then
    _uid=$(id -u 2>/dev/null || echo 1000)
    if [ -d "/run/user/$_uid" ]; then
        XDG_RUNTIME_DIR="/run/user/$_uid"
    elif [ -d /run/user/1000 ]; then
        XDG_RUNTIME_DIR=/run/user/1000
    fi
    [ -n "${XDG_RUNTIME_DIR:-}" ] && export XDG_RUNTIME_DIR
fi

# WAYLAND_DISPLAY: keep it if its socket exists, else look for wayland-0/1.
_wl_ok=0
if [ -n "${WAYLAND_DISPLAY:-}" ] && [ -n "${XDG_RUNTIME_DIR:-}" ] && \
   [ -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]; then
    _wl_ok=1
elif [ -n "${XDG_RUNTIME_DIR:-}" ]; then
    for _c in wayland-0 wayland-1; do
        if [ -S "$XDG_RUNTIME_DIR/$_c" ]; then
            WAYLAND_DISPLAY=$_c
            export WAYLAND_DISPLAY
            _wl_ok=1
            break
        fi
    done
fi

# SDL_VIDEODRIVER: honour one set by the caller. Otherwise, on the real device
# use kmsdrm: labwc there is a 1920x1080 desktop, not the 320x170 panel, and
# its wayland-0 socket can be stale. Elsewhere wayland > kmsdrm. With no
# display at all, fail: running offscreen would look like a hung launcher.
if [ -z "${SDL_VIDEODRIVER:-}" ]; then
    _card=0
    for _c in "$DRI_DIR"/card[0-9]*; do
        [ -e "$_c" ] && _card=1
    done
    if [ -e "$DRI_DIR/cardputer-zero-internal" ]; then
        SDL_VIDEODRIVER=kmsdrm
    elif [ "$_wl_ok" = 1 ]; then
        SDL_VIDEODRIVER=wayland
    elif [ "$_card" = 1 ]; then
        SDL_VIDEODRIVER=kmsdrm
    else
        echo "cardchive: no display found (no $DRI_DIR/card* or Wayland socket)" |
            tee -a "$LOG" >&2
        exit 1
    fi
    export SDL_VIDEODRIVER
fi

{
    echo "--- cardchive launch $(date -Iseconds 2>/dev/null) ---"
    echo "user=$(id -un) uid=$(id -u) driver=$SDL_VIDEODRIVER" \
         "WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-} XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-}"
} >>"$LOG" 2>&1

PYTHONPATH="$APP_DIR${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONPATH
exec python3 -m cardchive --fullscreen "$@" >>"$LOG" 2>&1
