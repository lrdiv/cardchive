"""Stream a few seconds of the Cornell show and exercise the controls.

Usage: .venv/bin/python scripts/smoke_player.py [identifier]
"""
import sys
import time

from cardchive.archive import ArchiveClient
from cardchive.player import Player

ident = sys.argv[1] if len(sys.argv) > 1 else "gd77-05-08.sbd.hicks.4982.sbeok.shnf"
tracks = ArchiveClient().tracks(ident)
print(f"{len(tracks)} tracks; first: {tracks[0].title} ({tracks[0].length:.0f}s)")

p = Player()


def show(label):
    st = p.status()
    t = tracks[st["index"]] if 0 <= st["index"] < len(tracks) else None
    print(f"{label:<12} idx={st['index']} {t.title if t else '-':<22} "
          f"pos={st['position']:6.1f}/{st['duration']:6.1f} paused={st['paused']} "
          f"buf={st['buffering']} vol={st['volume']} running={p.running}")


p.play(tracks)
time.sleep(6); show("playing")
p.toggle_pause(); time.sleep(1); show("paused")
p.toggle_pause(); time.sleep(1)
p.seek(30); time.sleep(2); show("seek +30")
p.next(); time.sleep(4); show("next")
p.prev(); time.sleep(2); show("prev")
p.jump(5); time.sleep(3); show("jump(5)")
p.volume(-20); time.sleep(1); show("vol -20")
p.stop(); print("stopped; running =", p.running)
