"""Non-blocking facade over Player.

All mpv socket I/O happens on one worker thread. The UI thread only queues
commands and reads a snapshot of the last status, so a stalled or frozen mpv
can never block a frame. A single thread owning the socket also means no
locking around the IPC itself.
"""
from __future__ import annotations

import queue
import threading
import time
import traceback
from typing import Callable, List, Optional

from .archive import Track
from .player import Player, PlayerError, PlayerTimeout

POLL_INTERVAL = 0.5   # seconds between status polls while playing
STALL_AFTER = 3.0     # no successful poll for this long => "not responding"


class AsyncPlayer:
    def __init__(self, player: Optional[Player] = None):
        self._p = player or Player()  # raises PlayerError if mpv is missing
        self._q: "queue.Queue[Optional[Callable[[], None]]]" = queue.Queue()
        self._lock = threading.Lock()
        self._status: dict = {}
        self._last_ok = 0.0
        self._starting = False
        self._tracks: List[Track] = []
        self.error: Optional[str] = None
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    # -- state (safe to read from the UI thread; never blocks) --------------
    @property
    def tracks(self) -> List[Track]:
        return self._tracks

    @property
    def running(self) -> bool:
        return self._starting or self._p.running

    @property
    def starting(self) -> bool:
        """play() is queued or mpv is still launching (socket not connected)."""
        return self._starting

    @property
    def finished(self) -> bool:
        return not self._starting and self._p.finished

    @property
    def crashed(self) -> bool:
        return not self._starting and self._p.crashed

    @property
    def stalled(self) -> bool:
        """mpv is alive but hasn't answered a status poll recently."""
        return (not self._starting and self._p.running
                and time.monotonic() - self._last_ok > STALL_AFTER)

    @property
    def bass(self) -> bool:
        return self._p.bass

    def status(self) -> dict:
        with self._lock:
            return dict(self._status)

    # -- commands (queued; return immediately) ------------------------------
    def play(self, tracks: List[Track], start: int = 0) -> None:
        self._tracks = list(tracks)
        self._starting = True
        self.error = None
        with self._lock:
            self._status = {}

        def job():
            try:
                self._p.play(self._tracks, start=start)
                self._last_ok = time.monotonic()
            except Exception:
                self._p.stop()  # don't leave a half-started mpv behind
                raise
            finally:
                self._starting = False

        self._q.put(job)

    def stop(self) -> None:
        self._q.put(self._p.stop)

    def toggle_pause(self) -> None:
        self._q.put(self._p.toggle_pause)

    def seek(self, seconds: float) -> None:
        self._q.put(lambda: self._p.seek(seconds))

    def next(self) -> None:
        self._q.put(self._p.next)

    def prev(self) -> None:
        self._q.put(self._p.prev)

    def jump(self, index: int) -> None:
        self._q.put(lambda: self._p.jump(index))

    def volume(self, delta: int) -> None:
        self._q.put(lambda: self._p.volume(delta))

    def set_bass(self, on: bool) -> None:
        # Recorded at once, so the next play() has it even if the queued job
        # is dropped because mpv stopped responding.
        self._p.bass = on

        def job():
            if self._p.running:
                self._p.apply_bass()

        self._q.put(job)

    def close(self, timeout: float = 6.0) -> None:
        """Stop mpv and the worker. Blocks (once, at shutdown)."""
        while True:  # a queued play() must not start mpv while we're leaving
            try:
                self._q.get_nowait()
            except queue.Empty:
                break
        self._q.put(self._p.stop)
        self._q.put(None)
        self._thread.join(timeout)
        if self._thread.is_alive():  # stuck, e.g. still waiting for mpv to start
            kill = getattr(self._p, "kill", None)
            if kill:
                kill()
                self._thread.join(1.0)

    # -- worker -------------------------------------------------------------
    def _loop(self) -> None:
        next_poll = 0.0
        while True:
            try:
                job = self._q.get(timeout=max(0.0, next_poll - time.monotonic()))
            except queue.Empty:
                job = False  # timed out: time to poll
            if job is None:
                return
            if job:
                self._run(job)
                if self._q.empty():
                    next_poll = 0.0  # refresh the snapshot right after a command
                    continue
            if time.monotonic() >= next_poll:
                self._poll()
                next_poll = time.monotonic() + POLL_INTERVAL

    def _run(self, job: Callable[[], None]) -> None:
        try:
            job()
        except PlayerTimeout:
            self.error = "mpv is not responding"
            self._drain()  # queued input is stale by now; don't wait on each
        except PlayerError as e:
            self.error = str(e)
        except Exception as e:  # the worker must survive, or all controls die
            traceback.print_exc()
            self.error = str(e) or e.__class__.__name__

    def _drain(self) -> None:
        keep_close = False
        while True:
            try:
                job = self._q.get_nowait()
            except queue.Empty:
                break
            if job is None:
                keep_close = True
        if keep_close:
            self._q.put(self._p.stop)
            self._q.put(None)

    def _poll(self) -> None:
        if self._starting or not self._p.running:
            return
        try:
            st = self._p.status()
        except PlayerError:
            return  # a timeout just lets _last_ok age until `stalled` is true
        except Exception:
            traceback.print_exc()
            return
        with self._lock:
            self._status = st
        self._last_ok = time.monotonic()
