"""Test Player's IPC handling against a fake mpv socket (no mpv process)."""
import json
import socket
import threading

import pytest

from cardchive.archive import Track
from cardchive.player import BASS_FILTER, Player, PlayerError


def make_player(handler):
    """Player wired to a fake server. handler(cmd_list) -> reply dict
    or list of dicts (extra messages are sent before the reply)."""
    a, b = socket.socketpair()

    def serve():
        buf = b""
        while True:
            data = b.recv(4096)
            if not data:
                return
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                req = json.loads(line)
                out = handler(req["command"])
                for m in (out if isinstance(out, list) else [out]):
                    if "error" in m:
                        m = dict(m, request_id=req["request_id"])
                    b.sendall(json.dumps(m).encode() + b"\n")

    threading.Thread(target=serve, daemon=True).start()
    p = Player(mpv_path="/usr/bin/true")
    a.settimeout(2)
    p._sock = a
    return p


def test_command_returns_data():
    p = make_player(lambda c: {"error": "success", "data": 42})
    assert p._cmd("get_property", "volume") == 42


def test_events_before_reply_are_skipped():
    p = make_player(lambda c: [{"event": "property-change", "name": "x"},
                               {"event": "playback-restart"},
                               {"error": "success", "data": 7}])
    assert p._cmd("get_property", "x") == 7


def test_error_raises():
    p = make_player(lambda c: {"error": "property unavailable"})
    with pytest.raises(PlayerError):
        p._cmd("get_property", "time-pos")


def test_status_is_one_round_trip_and_parses():
    sent = []

    def handler(cmd):
        sent.append(cmd)
        return {"error": "success", "data": "3|12.5|300.0|yes|no|80.000000"}

    p = make_player(handler)
    assert p.status() == {"index": 3, "position": 12.5, "duration": 300.0,
                          "paused": True, "buffering": False, "volume": 80.0}
    assert len(sent) == 1 and sent[0][0] == "expand-text"


def test_status_before_file_loads_uses_defaults():
    p = make_player(lambda c: {"error": "success", "data": "0|0|0|no|no|100.000000"})
    s = p.status()
    assert s["position"] == 0.0 and s["paused"] is False and s["index"] == 0


def test_status_garbage_raises_player_error():
    p = make_player(lambda c: {"error": "success", "data": "nonsense"})
    with pytest.raises(PlayerError):
        p.status()


def test_status_error_raises():
    p = make_player(lambda c: {"error": "invalid parameter"})
    with pytest.raises(PlayerError):
        p.status()


def test_not_playing_raises():
    p = Player(mpv_path="/usr/bin/true")
    with pytest.raises(PlayerError):
        p.toggle_pause()


def test_missing_mpv_raises(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _: None)
    with pytest.raises(PlayerError):
        Player()


def test_broken_pipe_becomes_player_error():
    a, b = socket.socketpair()
    p = Player(mpv_path="/usr/bin/true")
    p._sock = a
    b.close()
    with pytest.raises(PlayerError):
        p._cmd("get_property", "volume")


def test_finished_vs_crashed_vs_running():
    import subprocess
    p = Player(mpv_path="/usr/bin/true")
    assert not p.finished and not p.crashed  # no process yet
    p._proc = subprocess.Popen(["/usr/bin/true"]); p._proc.wait()
    assert p.finished and not p.crashed and not p.running
    p._proc = subprocess.Popen(["/usr/bin/false"]); p._proc.wait()
    assert p.crashed and not p.finished
    p._proc = subprocess.Popen(["/bin/sleep", "5"])
    assert p.running and not p.finished and not p.crashed
    p._proc.kill(); p._proc.wait()


def _prev_commands(status_line):
    sent = []

    def handler(cmd):
        sent.append(cmd)
        data = status_line if cmd[0] == "expand-text" else None
        return {"error": "success", "data": data}

    make_player(handler).prev()
    return [c for c in sent if c[0] != "expand-text"]


def test_prev_restarts_on_first_track():
    assert _prev_commands("0|1.0|300|no|no|100") == [["seek", 0, "absolute"]]


def test_prev_restarts_when_late_in_track():
    assert _prev_commands("5|40.0|300|no|no|100") == [["seek", 0, "absolute"]]


def test_prev_goes_back_early_in_a_later_track():
    assert _prev_commands("5|1.0|300|no|no|100") == [["playlist-prev"]]


def test_mpv_is_tied_to_parent_where_setpriv_exists(monkeypatch):
    from cardchive import player as mod
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    assert mod._die_with_parent() == ["/usr/bin/setpriv", "--pdeathsig", "KILL", "--"]
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert mod._die_with_parent() == []


def test_apply_bass_sets_and_clears_the_filter():
    sent = []

    def handler(cmd):
        sent.append(cmd)
        return {"error": "success"}

    p = make_player(handler)
    p.bass = True
    p.apply_bass()
    p.bass = False
    p.apply_bass()
    assert sent == [["af", "set", BASS_FILTER], ["af", "set", ""]]
