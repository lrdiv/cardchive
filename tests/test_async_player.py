"""AsyncPlayer must never block its caller, however badly the player stalls."""
import threading
import time

import pytest

from cardchive import async_player as ap_mod
from cardchive.async_player import AsyncPlayer
from cardchive.player import PlayerError, PlayerTimeout


class SlowPlayer:
    """Stands in for Player; every call can be made to block or fail."""

    def __init__(self):
        self.running = True
        self.finished = self.crashed = False
        self.tracks = []
        self.bass = False
        self.calls = []
        self.fail = None
        self.gate = threading.Event()  # clear it to make calls block
        self.gate.set()

    def _do(self, name):
        self.calls.append(name)
        self.gate.wait(5)
        if self.fail:
            raise self.fail

    def status(self):
        self._do("status")
        return {"index": 1, "position": 5.0, "duration": 100.0, "paused": False,
                "buffering": False, "volume": 100}

    def play(self, tracks, start=0):
        self._do("play")
        self.running = True

    def stop(self):
        self.calls.append("stop")
        self.running = False

    def toggle_pause(self): self._do("toggle_pause")
    def seek(self, s): self._do("seek")
    def next(self): self._do("next")
    def prev(self): self._do("prev")
    def jump(self, i): self._do("jump")
    def volume(self, d): self._do("volume")
    def apply_bass(self): self._do("apply_bass")


def wait_for(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def pair():
    sp = SlowPlayer()
    ap = AsyncPlayer(sp)
    yield ap, sp
    sp.gate.set()
    ap.close()


def timed(fn, *a):
    t = time.monotonic()
    fn(*a)
    return time.monotonic() - t


def test_calls_return_immediately_while_player_is_blocked(pair):
    ap, sp = pair
    sp.gate.clear()  # every player call now blocks
    for call, args in [(ap.toggle_pause, ()), (ap.seek, (10,)), (ap.next, ()),
                       (ap.prev, ()), (ap.volume, (5,)), (ap.jump, (2,)),
                       (ap.status, ()), (lambda: ap.running, ())]:
        assert timed(call, *args) < 0.05


def test_status_snapshot_updates_after_poll(pair):
    ap, sp = pair
    assert wait_for(lambda: ap.status().get("position") == 5.0)


def test_play_sets_tracks_and_running_immediately(pair):
    ap, sp = pair
    sp.running = False
    sp.gate.clear()
    ap.play(["t1", "t2"], start=1)
    assert ap.tracks == ["t1", "t2"]
    assert ap.running          # "starting" counts as running: no flicker
    assert not ap.finished and not ap.crashed
    sp.gate.set()
    assert wait_for(lambda: sp.calls.count("play") == 1)


def test_commands_run_in_order(pair):
    ap, sp = pair
    sp.gate.clear()
    ap.toggle_pause(); ap.seek(1); ap.next()
    sp.calls.clear()
    sp.gate.set()
    assert wait_for(lambda: [c for c in sp.calls if c != "status"][:3]
                    == ["toggle_pause", "seek", "next"])


def test_timeout_drops_stale_queue_and_sets_error(pair):
    ap, sp = pair
    sp.gate.clear()
    ap.toggle_pause()                      # the one that will time out
    assert wait_for(lambda: "toggle_pause" in sp.calls)
    for _ in range(20):
        ap.seek(10)                        # user mashes keys while frozen
    sp.fail = PlayerTimeout("mpv is not responding")
    sp.calls.clear()
    sp.gate.set()
    assert wait_for(lambda: ap.error == "mpv is not responding")
    time.sleep(0.2)
    assert sp.calls.count("seek") == 0     # stale input was discarded


def test_stalled_flag_after_no_successful_poll(pair, monkeypatch):
    ap, sp = pair
    monkeypatch.setattr(ap_mod, "STALL_AFTER", 0.2)
    assert wait_for(lambda: ap.status() != {})
    assert not ap.stalled
    sp.fail = PlayerTimeout("x")           # polls now fail
    assert wait_for(lambda: ap.stalled)
    sp.fail = None                         # mpv comes back
    assert wait_for(lambda: not ap.stalled)


def test_play_failure_sets_error_and_cleans_up(pair):
    ap, sp = pair
    sp.fail = PlayerError("mpv exited during startup")
    ap.play(["t"])
    assert wait_for(lambda: ap.error == "mpv exited during startup")
    assert "stop" in sp.calls
    assert not ap._starting


def test_close_is_prompt_and_stops_mpv(pair):
    ap, sp = pair
    assert timed(ap.close) < 1.0
    assert "stop" in sp.calls and not ap._thread.is_alive()


@pytest.mark.parametrize("call", ["play", "toggle_pause", "status"])
def test_worker_survives_unexpected_errors(pair, call):
    ap, sp = pair
    sp.fail = OSError("boom")
    if call == "play":
        ap.play(["t"])
    elif call == "toggle_pause":
        ap.toggle_pause()
    assert wait_for(lambda: call in sp.calls)
    time.sleep(0.05)
    sp.fail = None
    ap.seek(1)
    assert wait_for(lambda: "seek" in sp.calls)
    assert ap._thread.is_alive() and not ap.starting


def test_close_kills_a_stuck_player_and_skips_queued_play():
    class Stuck(SlowPlayer):
        def kill(self):
            self.calls.append("kill")
            self.gate.set()

    sp = Stuck()
    ap = AsyncPlayer(sp)
    sp.gate.clear()
    ap.play(["a"])
    assert wait_for(lambda: "play" in sp.calls)
    ap.play(["b"])  # still queued when we quit
    ap.close(timeout=0.1)
    assert "kill" in sp.calls and sp.calls.count("play") == 1
    assert not ap._thread.is_alive()


def test_bass_is_recorded_at_once_and_applied_on_the_worker(pair):
    ap, sp = pair
    sp.gate.clear()
    assert timed(ap.set_bass, True) < 0.05
    assert ap.bass and sp.bass
    sp.gate.set()
    assert wait_for(lambda: "apply_bass" in sp.calls)
