"""mpv-backed player controlled over its JSON IPC socket."""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from typing import Any, List, Optional

from .archive import Track


class PlayerError(RuntimeError):
    pass


class PlayerTimeout(PlayerError):
    """mpv is alive but did not answer in time (stalled or frozen)."""


# One expand-text request returns every status value at once. `=` asks for the
# raw value, and the `:default` is used while a property isn't available yet
# (e.g. right after start, before the file has loaded).
_STATUS_PROPS = [("playlist-pos", "0"), ("time-pos", "0"), ("duration", "0"),
                 ("pause", "no"), ("paused-for-cache", "no"), ("volume", "100")]
_STATUS_FMT = "|".join(f"${{={name}:{default}}}" for name, default in _STATUS_PROPS)


# Low-shelf boost for headphones. The level is lowered first so that the boost
# has headroom and doesn't clip.
BASS_FILTER = "lavfi=[volume=-4dB,bass=g=8:f=110]"


def _die_with_parent() -> List[str]:
    """Command prefix that makes the kernel kill mpv if this process dies
    without cleaning up (SIGKILL, crash). Linux only; setpriv is in util-linux.
    """
    setpriv = shutil.which("setpriv")
    return [setpriv, "--pdeathsig", "KILL", "--"] if setpriv else []


class Player:
    def __init__(self, mpv_path: Optional[str] = None):
        self.mpv = mpv_path or shutil.which("mpv")
        if not self.mpv:
            raise PlayerError("mpv not found; install it (brew/apt install mpv)")
        self._proc: Optional[subprocess.Popen] = None
        self._sock: Optional[socket.socket] = None
        self._sockdir: Optional[str] = None
        self._buf = b""
        self._req = 0
        self.tracks: List[Track] = []
        self.bass = False  # applies to this and every later show

    # -- lifecycle ---------------------------------------------------------
    def play(self, tracks: List[Track], start: int = 0) -> None:
        self.stop()
        self.tracks = tracks
        self._sockdir = tempfile.mkdtemp(prefix="cardchive-")
        path = os.path.join(self._sockdir, "mpv.sock")
        if len(path) > 100:  # AF_UNIX limit is 104 on macOS; mpv silently skips the socket
            shutil.rmtree(self._sockdir, ignore_errors=True)
            self._sockdir = tempfile.mkdtemp(prefix="dp-", dir="/tmp")
            path = os.path.join(self._sockdir, "mpv.sock")
        self._log = open(os.path.join(self._sockdir, "mpv.log"), "wb")
        self._proc = subprocess.Popen(
            [*_die_with_parent(), self.mpv, "--no-video", "--no-terminal", "--idle=no",
             "--really-quiet", f"--input-ipc-server={path}",
             f"--playlist-start={start}",
             *([f"--af={BASS_FILTER}"] if self.bass else []),
             *[t.url for t in tracks]],
            stdout=subprocess.DEVNULL, stderr=self._log)
        self._connect(path)

    def _connect(self, path: str) -> None:
        for _ in range(120):  # 0.1s each: 12s total
            if self._proc and self._proc.poll() is not None:
                raise PlayerError("mpv exited during startup")
            try:
                s = socket.socket(socket.AF_UNIX)
                s.connect(path)
                s.settimeout(2)
                self._sock = s
                return
            except OSError:
                time.sleep(0.1)
        detail = ""
        try:
            with open(os.path.join(os.path.dirname(path), "mpv.log"), errors="replace") as f:
                detail = f.read().strip().splitlines()[-1:]
                detail = f": {detail[0]}" if detail else ""
        except (OSError, IndexError):
            pass
        raise PlayerError(f"timed out connecting to mpv{detail}")

    def stop(self) -> None:
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._proc:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait()  # reap it; a frozen mpv ignores SIGTERM
            self._proc = None
        if self._sockdir:
            shutil.rmtree(self._sockdir, ignore_errors=True)
            self._sockdir = None
        if getattr(self, "_log", None):
            self._log.close()
            self._log = None
        self._buf = b""

    def kill(self) -> None:
        """Kill mpv at once. Safe to call while another thread is in play()."""
        proc = self._proc
        if proc:
            proc.kill()

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    @property
    def finished(self) -> bool:
        """True if mpv exited normally, i.e. the playlist played to the end.
        False while running, after stop(), and after a crash (non-zero exit)."""
        return self._proc is not None and self._proc.poll() == 0

    @property
    def crashed(self) -> bool:
        rc = self._proc.poll() if self._proc else None
        return rc is not None and rc != 0

    # -- IPC ---------------------------------------------------------------
    def _cmd(self, *args: Any) -> Any:
        if not self._sock:
            raise PlayerError("not playing")
        self._req += 1
        req = self._req
        try:
            self._sock.sendall(json.dumps(
                {"command": list(args), "request_id": req}).encode() + b"\n")
            while True:
                while b"\n" not in self._buf:
                    chunk = self._sock.recv(4096)
                    if not chunk:
                        raise PlayerError("mpv closed the connection")
                    self._buf += chunk
                line, self._buf = self._buf.split(b"\n", 1)
                msg = json.loads(line)
                # Skip async events and late replies to earlier (timed-out)
                # requests; only our own request_id counts.
                if "error" in msg and msg.get("request_id") == req:
                    if msg["error"] != "success":
                        raise PlayerError(msg["error"])
                    return msg.get("data")
        except socket.timeout as e:
            raise PlayerTimeout("mpv is not responding") from e
        except OSError as e:  # broken pipe / timeout: mpv exited or stalled
            raise PlayerError(f"mpv connection lost: {e}") from e

    # -- controls ----------------------------------------------------------
    def toggle_pause(self) -> None:
        self._cmd("cycle", "pause")

    def seek(self, seconds: float) -> None:
        self._cmd("seek", seconds, "relative")

    def next(self) -> None:
        self._cmd("playlist-next")

    def prev(self) -> None:
        # Like most players: restart the track if we're a few seconds in, and
        # also on the first track, where there is no previous one to go to.
        st = self.status()
        if st["position"] > 3 or st["index"] == 0:
            self._cmd("seek", 0, "absolute")
        else:
            self._cmd("playlist-prev")

    def jump(self, index: int) -> None:
        self._cmd("set_property", "playlist-pos", index)

    def volume(self, delta: int) -> None:
        self._cmd("add", "volume", delta)

    def apply_bass(self) -> None:
        """Make the running mpv match `bass`."""
        self._cmd("af", "set", BASS_FILTER if self.bass else "")

    # -- state -------------------------------------------------------------
    def status(self) -> dict:
        """All status values in a single IPC round trip."""
        raw = self._cmd("expand-text", _STATUS_FMT)
        try:
            idx, pos, dur, paused, buffering, vol = str(raw).split("|")
            return {"index": int(float(idx)), "position": float(pos),
                    "duration": float(dur), "paused": paused == "yes",
                    "buffering": buffering == "yes", "volume": float(vol)}
        except ValueError as e:
            raise PlayerError(f"unexpected status from mpv: {raw!r}") from e
