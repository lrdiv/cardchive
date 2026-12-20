import json
import os
import time
from pathlib import Path

import pytest

from cardchive.archive import Artist, ArchiveClient, Recording, parse_search, parse_tracks
from cardchive.cache import (JsonCache, add_recent, artist_key, load_artist,
                             recent_artists, saved_artists, toggle_saved)
from cardchive.sources import classify, group_shows

FIX = Path(__file__).parent / "fixtures"


def _recs():
    return parse_search(json.loads((FIX / "search_1977.json").read_text()))


def test_parse_search_handles_missing_fields():
    recs = _recs()
    assert len(recs) > 300
    assert all(len(r.date) == 10 for r in recs)
    assert any(r.avg_rating == 0.0 for r in recs)


def test_cornell_picks_a_good_source():
    shows = {s.date: s for s in group_shows(_recs())}
    cornell = shows["1977-05-08"]
    assert classify(cornell.best) in ("sbd", "matrix")
    assert cornell.best.num_reviews >= 3
    assert cornell.alternates


def test_shows_sorted_by_date():
    dates = [s.date for s in group_shows(_recs())]
    assert dates == sorted(dates) and len(dates) == len(set(dates))


def test_parse_tracks():
    payload = json.loads((FIX / "meta_cornell.json").read_text())
    tracks = parse_tracks(payload, "gd77-05-08.sbd.hicks.4982.sbeok.shnf")
    assert len(tracks) == 20
    assert tracks[0].title == "Minglewood Blues"
    assert abs(tracks[0].length - 381) < 1
    assert tracks[0].url.endswith("gd77-05-08eaton-d1t01.mp3")
    assert [t.number for t in tracks] == sorted(t.number for t in tracks)


def test_placeholder_dated_items_are_not_shows():
    recs = _recs()
    assert not any("-00-00" in r.identifier for r in recs)
    # the "gd1977-00-00" tuning tape used to create a phantom January show
    assert not any(r.date.startswith("1977-01") for r in recs)
    assert not any(s.date.startswith("1977-01") for s in group_shows(recs))


def test_placeholder_filter_keeps_real_dates():
    from cardchive.archive import _PLACEHOLDER_DATE as P
    assert P.search("gd1977-00-00.125546.tuning.murphy.flac")
    assert P.search("gd77-00-00.sbd.something")
    # month known, day unknown: a real recording, so it must be kept
    assert not P.search("gd1970-07-00.aud.miller.106571.flac16")
    assert not P.search("gd1977-05-08.sbd.cantor.sacks.266.shnf")
    assert not P.search("gd77-05-08.sbd.hicks.4982.sbeok.shnf")
    assert not P.search("gd1995-07-09.sbd.miller.100.flac16")


def test_parse_tracks_unescapes_and_dedupes_entity_copies():
    from cardchive.archive import parse_tracks
    payload = {"files": [
        {"name": "a.mp3", "format": "VBR MP3", "track": "1",
         "title": "Don&#39;t Ease Me In", "length": "180.2"},
        {"name": "b.mp3", "format": "VBR MP3", "track": "1",
         "title": "Don't Ease Me In", "length": "180.4"},
        {"name": "c.mp3", "format": "VBR MP3", "track": "2",
         "title": "Truckin&amp;Jam", "length": "300"},
    ]}
    tracks = parse_tracks(payload, "x")
    assert [t.title for t in tracks] == ["Don't Ease Me In", "Truckin&Jam"]


def test_parse_tracks_collapses_backslash_escaped_vbr_copies():
    from cardchive.archive import parse_tracks
    payload = {"files": [
        {"name": "d1t02.mp3", "format": "VBR MP3", "track": "02",
         "title": "Franklin's Tower", "length": "13:25"},
        {"name": "d1t02_vbr.mp3", "format": "VBR MP3", "track": "02",
         "title": "Franklin\\'s Tower", "length": "13:25"},
        {"name": "d1t01_vbr.mp3", "format": "VBR MP3", "track": "01",
         "title": "Help on the Way \\>", "length": "12:50"},
        {"name": "d1t01.mp3", "format": "VBR MP3", "track": "01",
         "title": "Help on the Way >", "length": "12:50"},
    ]}
    tracks = parse_tracks(payload, "x")
    assert [t.title for t in tracks] == ["Help on the Way >", "Franklin's Tower"]


def _mp3(name, track, title):
    return {"name": name, "format": "VBR MP3", "track": track, "title": title,
            "length": "1"}


def test_per_disc_numbering_keeps_every_song_in_disc_order():
    tracks = parse_tracks({"files": [
        _mp3("x-d1t1.mp3", "1", "Tuning"), _mp3("x-d1t2.mp3", "2", "Bertha"),
        _mp3("x-d2t1.mp3", "1", "Tuning"), _mp3("x-d2t2.mp3", "2", "Dark Star"),
    ]}, "x")
    assert [t.title for t in tracks] == ["Tuning", "Bertha", "Tuning", "Dark Star"]
    assert [t.number for t in tracks] == [1, 2, 3, 4]


def test_untagged_vbr_copies_collapse_by_filename_number():
    tracks = parse_tracks({"files": [
        _mp3("d1t01.mp3", None, "Bertha"), _mp3("d1t01_vbr.mp3", None, "Bertha"),
    ]}, "x")
    assert [(t.number, t.title) for t in tracks] == [(1, "Bertha")]


class _Search:
    def __init__(self, result):
        self.result, self.calls = result, 0

    def search_artist(self, name):
        self.calls += 1
        return self.result


def test_empty_artist_is_not_cached(tmp_path):
    client, cache = _Search([]), JsonCache(tmp_path)
    load_artist(client, cache, "Grateful Dead")
    load_artist(client, cache, "Grateful Dead")
    assert client.calls == 2


@pytest.mark.parametrize("bad", [[], 7, {"a": 1},
                                 [{"identifier": "x", "date": "d", "new": 1}]])
def test_unusable_cache_entry_is_refetched(tmp_path, bad):
    cache = JsonCache(tmp_path)
    cache.set(artist_key("Grateful Dead"), bad)
    good = [Recording("id", "1977-05-08")]
    assert load_artist(_Search(good), cache, "Grateful Dead") == good
    assert load_artist(_Search([]), cache, "Grateful Dead") == good  # rewritten
    assert not list(tmp_path.glob("*.tmp"))


def test_search_error_reply_raises():
    client = ArchiveClient()
    client._get_json = lambda *a: {"error": "backend unavailable"}
    with pytest.raises(ValueError):
        client.search_artist("Grateful Dead")


def test_artist_key_is_filename_safe():
    assert artist_key("Grateful Dead") == "artist-grateful-dead"
    assert artist_key("../../etc/passwd") == "artist-etc-passwd"
    assert artist_key("***") == "artist-artist"


def test_saved_and_recent_artists(tmp_path):
    cache = JsonCache(tmp_path)
    assert saved_artists(cache) == [] and recent_artists(cache) == []
    assert toggle_saved(cache, "Phish") is True
    assert toggle_saved(cache, "Phish") is False
    for n in "abcdefghij":
        add_recent(cache, n)
    add_recent(cache, "c")
    recent = recent_artists(cache)
    assert recent[0] == "c" and len(recent) == 8 and len(set(recent)) == 8


def test_search_artists_counts_creators():
    client = ArchiveClient()
    seen = {}

    def fake(url, params=None):
        seen["q"] = dict(params)["q"]
        docs = [{"creator": "Phish"}] * 3 + [{"creator": ["Phish Tribute"]}]
        return {"response": {"docs": docs}}
    client._get_json = fake
    got = client.search_artists("phi sh")
    assert [(a.name, a.count) for a in got] == [("Phish", 3), ("Phish Tribute", 1)]
    assert "phi AND sh*" in seen["q"]
    assert client.search_artists("   ") == []


def test_search_artists_expands_aliases():
    client = ArchiveClient()
    qs = []

    def fake(url, params=None):
        qs.append(dict(params)["q"])
        return {"response": {"docs": [{"creator": "Sound Tribe Sector 9"}]}}
    client._get_json = fake
    got = client.search_artists("STS9")
    assert [a.name for a in got] == ["Sound Tribe Sector 9"]
    assert "STS9" not in qs[0]
    assert "Sound AND Tribe AND Sector AND 9*" in qs[0]
    client.search_artists("  sts9 ")  # case and spacing don't matter
    assert qs[1] == qs[0]
    client.search_artists("sts")  # only whole-text matches expand
    assert "sts*" in qs[2]


def test_search_artist_query_is_escaped_and_paged():
    client = ArchiveClient()
    qs = []

    def fake(url, params=None):
        qs.append(dict(params)["q"])
        return {"response": {"docs": []}}
    client._get_json = fake
    client.search_artist('Foo "Bar" (live)')
    assert qs == ['collection:etree AND creator:"Foo \\"Bar\\" \\(live\\)"']


def test_search_artist_keeps_only_exact_creator_matches():
    client = ArchiveClient()

    def doc(ident, creator):
        return {"identifier": ident, "date": "2000-01-01", "creator": creator}
    client._get_json = lambda *a, **k: {"response": {"docs": [
        doc("a", "Phish"), doc("b", ["phish"]), doc("c", "Dead Phish Orchestra")]}}
    assert [r.identifier for r in client.search_artist("Phish")] == ["a", "b"]


def test_popular_and_letter_queries():
    client = ArchiveClient()
    seen = []

    def fake(url, params=None):
        seen.append(dict(params)["q"])
        names = ["The Grateful Dead", "Garaj Mahal", "garcia band", "Phish", "7 Walkers"]
        return {"response": {"docs": [{"creator": n} for n in names]}}
    client._get_json = fake
    assert len(client.popular_artists()) == 5 and seen[0] == "collection:etree"
    # alphabetical, and only names that really start with the letter
    assert [a.name for a in client.artists_starting_with("g")] == ["Garaj Mahal", "garcia band"]
    assert [a.name for a in client.artists_starting_with("#")] == ["7 Walkers"]
    assert "0* OR 1*" in seen[-1]
    assert client.artists_starting_with("%") == []


def test_load_popular_is_cached_and_falls_back_when_offline(tmp_path):
    from cardchive.cache import load_popular
    cache = JsonCache(tmp_path)

    class C:
        calls = 0
        fail = False
        def popular_artists(self):
            self.calls += 1
            if self.fail:
                raise OSError("offline")
            return [Artist("Phish", 3)]
    c = C()
    assert load_popular(c, cache)[0].name == "Phish"
    load_popular(c, cache)
    assert c.calls == 1
    old = time.time() - 30 * 86400
    os.utime(cache._path("popular-artists"), (old, old))   # expired
    c.fail = True
    assert load_popular(c, cache)[0].name == "Phish"       # stale beats an error
