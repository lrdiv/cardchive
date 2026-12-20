"""Drive the UI headless with fixture data and a fake player."""
import json
import os
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from cardchive.archive import Artist, parse_search, parse_tracks
from cardchive.cache import JsonCache
from cardchive.player import PlayerError
from cardchive.ui import theme as T
from cardchive.ui.app import App
from cardchive.ui.screens import (ArtistsScreen, DiscoverScreen, FindScreen,
                                   HomeScreen, HubScreen, LettersScreen,
                                   MonthsScreen, NowPlayingScreen, ShowsScreen,
                                   TracksScreen, VenuesScreen, YearsScreen)

FIX = Path(__file__).parent / "fixtures"


class FakeClient:
    def search_artists(self, text):
        return [Artist("Grateful Dead", 421), Artist("Grateful Dead Tribute", 3)]

    def search_artist(self, name):
        return parse_search(json.loads((FIX / "search_1977.json").read_text()))

    def tracks(self, identifier):
        return parse_tracks(json.loads((FIX / "meta_cornell.json").read_text()), identifier)


class FakePlayer:
    def __init__(self):
        self.running = False
        self.finished = False
        self.crashed = False
        self.starting = False
        self.stalled = False   # explicit: __getattr__ below would make these truthy
        self.error = None
        self.tracks = []
        self.calls = []
        self.bass = False
        self._status = {"index": 0, "position": 83.0, "duration": 381.0,
                        "paused": False, "buffering": False, "volume": 100}

    def play(self, tracks, start=0):
        self.tracks, self.running = tracks, True
        self._status["index"] = start
        self.calls.append(("play", start))

    def status(self):
        return dict(self._status)

    def set_bass(self, on):
        self.bass = on

    def stop(self):
        self.running = False

    def __getattr__(self, name):  # toggle_pause, seek, next, prev, volume
        return lambda *a: self.calls.append((name,) + a)


def key(k):
    return pygame.event.Event(pygame.KEYDOWN, key=k)


def wait_loaded(app):
    for _ in range(200):
        app.update()
        if not getattr(app.screen, "loader", None):
            return
        time.sleep(0.01)
    raise AssertionError("loader never finished")


@pytest.fixture
def app(tmp_path):
    a = App(client=FakeClient(), player=FakePlayer(), cache=JsonCache(tmp_path))
    yield a
    pygame.quit()


def type_text(app, text):
    for ch in text:
        k = {" ": pygame.K_SPACE}.get(ch, getattr(pygame, f"K_{ch}", pygame.K_a))
        app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, unicode=ch))
        app.update()


def open_artist(app):
    """Home -> search 'grateful' -> open the first artist's hub."""
    assert isinstance(app.screen, HomeScreen)
    type_text(app, "grateful")
    press(app, pygame.K_RETURN); wait_loaded(app)
    assert [t for t, _ in app.screen.view.items][0] == "Grateful Dead"
    press(app, pygame.K_RETURN); wait_loaded(app)
    assert isinstance(app.screen, HubScreen)


def hub_item(app, prefix):
    labels = [t for t, _ in app.screen.view.items]
    app.screen.view.sel = next(i for i, t in enumerate(labels) if t.startswith(prefix))
    press(app, pygame.K_RETURN)


def open_show(app, year="1977", month="May", date="05-08"):
    """Drive Home -> Hub -> Years -> Months -> Shows -> Tracks for one show."""
    items = lambda: [t for t, _ in app.screen.view.items]
    open_artist(app)
    hub_item(app, "Browse by year")
    assert isinstance(app.screen, YearsScreen)
    app.screen.view.sel = items().index(year)
    press(app, pygame.K_RETURN)
    assert isinstance(app.screen, MonthsScreen)
    app.screen.view.sel = items().index(month)
    press(app, pygame.K_RETURN)
    assert isinstance(app.screen, ShowsScreen)
    app.screen.view.sel = [t.split()[0] for t in items()].index(date)
    press(app, pygame.K_RETURN); wait_loaded(app)
    assert isinstance(app.screen, TracksScreen)


def press(app, *keys):
    for k in keys:
        app.handle_event(key(k))
        app.update()


def test_browse_to_playback(app):
    assert isinstance(app.screen, HomeScreen)
    open_show(app)
    assert len(app.screen.view.items) == 20
    press(app, pygame.K_DOWN, pygame.K_DOWN, pygame.K_RETURN)
    assert isinstance(app.screen, NowPlayingScreen)
    assert app.player.calls[0] == ("play", 2)
    press(app, pygame.K_SPACE, pygame.K_RIGHT, pygame.K_e)
    names = [c[0] for c in app.player.calls]
    assert names[1:] == ["toggle_pause", "seek", "next"]
    # Now Playing -> Tracks -> Shows -> Months -> Years -> Hub
    press(app, *[pygame.K_BACKSPACE] * 5)
    assert isinstance(app.screen, HubScreen)
    press(app, pygame.K_BACKSPACE)
    assert isinstance(app.screen, HomeScreen)
    press(app, pygame.K_BACKSPACE)  # root: erases text, never quits
    assert app.running


def test_number_row_transport_keys(app):
    open_show(app)
    press(app, pygame.K_RETURN)
    press(app, pygame.K_4, pygame.K_5, pygame.K_6, pygame.K_7, pygame.K_8)
    assert app.player.calls[1:] == [("prev",), ("seek", -10), ("toggle_pause",),
                                    ("seek", 10), ("next",)]
    app.player.running = False  # 6 replays once playback has stopped
    press(app, pygame.K_6)
    assert app.player.calls[-1][0] == "play"
    app.draw(pygame.Surface(T.SIZE))


def test_months_list_counts_and_hides_empty_months(app):
    open_artist(app)
    hub_item(app, "Browse by year")
    app.screen.view.sel = [t for t, _ in app.screen.view.items].index("1977")
    press(app, pygame.K_RETURN)
    months = app.screen
    assert isinstance(months, MonthsScreen) and months.title == "1977"
    names = [t for t, _ in months.view.items]
    assert names == [n for n in MONTHS_ORDER if n in names]  # chronological
    assert "May" in names
    # the count tag matches the real number of shows that month
    may = dict(months.months)[5]
    assert dict(months.view.items)["May"] == f"{len(may)} shows"
    assert all(s.date.startswith("1977-05") for s in may)
    # every show in the year lands in exactly one month
    total = sum(len(v) for _, v in months.months)
    from cardchive.sources import group_shows
    assert total == len(group_shows(FakeClient().search_artist("Grateful Dead")))
    assert all(len(v) > 0 for _, v in months.months)


def test_month_selection_survives_going_back(app):
    open_show(app)
    press(app, pygame.K_BACKSPACE, pygame.K_BACKSPACE)  # Tracks, Shows
    assert isinstance(app.screen, MonthsScreen)
    assert app.screen.view.items[app.screen.view.sel][0] == "May"
    press(app, pygame.K_RETURN)
    assert app.screen.title == "May 1977"


MONTHS_ORDER = ["January", "February", "March", "April", "May", "June", "July",
                "August", "September", "October", "November", "December"]


def test_error_state_and_back(tmp_path):
    class Boom(FakeClient):
        def search_artist(self, name):
            raise OSError("no network")

    a = App(client=Boom(), player=FakePlayer(), cache=JsonCache(tmp_path))
    type_text(a, "grateful")
    press(a, pygame.K_RETURN); wait_loaded(a)
    press(a, pygame.K_RETURN); wait_loaded(a)
    assert isinstance(a.screen, HubScreen)
    assert a.screen.error == "no network"
    a.draw(pygame.Surface(T.SIZE))
    press(a, pygame.K_ESCAPE)
    assert isinstance(a.screen, HomeScreen)
    pygame.quit()


def test_missing_mpv_shows_error_not_crash(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _: None)
    a = App(client=FakeClient(), cache=JsonCache(tmp_path))
    open_show(a)
    press(a, pygame.K_RETURN)
    assert isinstance(a.screen, TracksScreen) and "mpv" in a.screen.error
    pygame.quit()


def test_source_cycling_loads_a_different_recording(app):
    asked = []
    orig = app.client.tracks
    app.client.tracks = lambda ident: (asked.append(ident), orig(ident))[1]
    open_show(app)
    press(app, pygame.K_r); wait_loaded(app)
    assert app.screen.src == 1
    assert len(asked) == 2 and asked[0] != asked[1]
    assert asked[1] == app.screen.sources[1].identifier


def test_escape_goes_back_and_quits_only_from_the_top(app):
    open_show(app)                                   # Tracks screen
    press(app, pygame.K_ESCAPE)
    assert isinstance(app.screen, ShowsScreen) and app.running
    press(app, pygame.K_ESCAPE, pygame.K_ESCAPE)     # Shows -> Months -> Years
    assert isinstance(app.screen, YearsScreen) and app.running
    press(app, pygame.K_ESCAPE, pygame.K_ESCAPE)     # Years -> Hub -> Home
    assert isinstance(app.screen, HomeScreen) and app.running
    press(app, pygame.K_BACKSPACE)                   # Backspace never quits
    assert app.running
    press(app, pygame.K_ESCAPE)                      # Esc at the root leaves the app
    assert not app.running


def test_spinner_while_mpv_starting(app):
    open_show(app)
    press(app, pygame.K_RETURN)
    assert isinstance(app.screen, NowPlayingScreen)
    app.player.starting = True
    surf = pygame.Surface(T.SIZE)
    app.draw(surf)
    a = pygame.image.tostring(surf, "RGB")
    time.sleep(0.2)                      # the spinner head moves with time
    app.draw(surf)
    assert pygame.image.tostring(surf, "RGB") != a
    app.player.starting = False


@pytest.mark.parametrize("name", ["SIGHUP", "SIGINT", "SIGTERM"])
def test_signals_leave_the_main_loop_and_shut_down(app, monkeypatch, name):
    import signal
    sig = getattr(signal, name)
    old = {s: signal.getsignal(s) for s in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)}
    monkeypatch.setattr(app, "update", lambda: os.kill(os.getpid(), sig))
    try:
        app.run(scale=1)
    finally:
        for s, handler in old.items():
            signal.signal(s, handler)
    assert not app.running and ("close",) in app.player.calls


def test_b_toggles_bass_and_it_is_remembered(app):
    open_show(app)
    press(app, pygame.K_RETURN)
    assert not app.player.bass
    press(app, pygame.K_b)
    assert app.player.bass
    again = App(client=FakeClient(), player=FakePlayer(), cache=app.cache)
    assert again.player.bass
    press(app, pygame.K_b)
    assert not app.player.bass
    assert not App(client=FakeClient(), player=FakePlayer(), cache=app.cache).player.bass


# -- new in cardchive: artist search, hub, adaptive browsing ---------------

def test_text_mode_types_letters_that_are_hotkeys_elsewhere(app):
    type_text(app, "qfxzcrbdswea")
    assert app.running and isinstance(app.screen, HomeScreen)
    assert app.screen.field.text == "qfxzcrbdswea"
    press(app, pygame.K_BACKSPACE)
    assert app.screen.field.text == "qfxzcrbdswe"


def test_home_lists_saved_and_recent_artists(app):
    open_artist(app)
    press(app, pygame.K_a)                      # A saves the artist
    assert "Grateful Dead" in app.cache.get("saved-artists")
    press(app, pygame.K_ESCAPE)
    assert isinstance(app.screen, HomeScreen)
    assert app.screen.results is not None       # still showing the search results
    again = App(client=FakeClient(), player=FakePlayer(), cache=app.cache)
    assert again.screen.view.items[0] == ("Grateful Dead", "saved")
    press(again, pygame.K_RETURN); wait_loaded(again)
    assert isinstance(again.screen, HubScreen)


def test_no_artists_found_shows_message_and_typing_dismisses_it(tmp_path):
    class Empty(FakeClient):
        def search_artists(self, text):
            return []
    a = App(client=Empty(), player=FakePlayer(), cache=JsonCache(tmp_path))
    type_text(a, "zzz")
    press(a, pygame.K_RETURN); wait_loaded(a)
    press(a, pygame.K_RETURN)
    assert a.screen.error == "No artists found"
    a.draw(pygame.Surface(T.SIZE))
    type_text(a, "y")
    assert a.screen.error is None and a.screen.field.text == "zzzy"


def test_hub_menu_entries(app):
    open_artist(app)
    labels = [t for t, _ in app.screen.view.items]
    assert [l.split("  ")[0] for l in labels] == [
        "Top rated", "Random show", "On this day", "Browse by year", "Venues", "Find…"]
    app.draw(pygame.Surface(T.SIZE))


def test_top_rated_is_sorted_best_first(app):
    open_artist(app)
    hub_item(app, "Top rated")
    assert isinstance(app.screen, ShowsScreen)
    ratings = [float(tag.split()[-1]) for _, tag in app.screen.view.items]
    assert ratings == sorted(ratings, reverse=True) and ratings[0] >= 4


def test_random_show_autoplays(app, monkeypatch):
    monkeypatch.setattr("random.choice", lambda seq: seq[0])
    open_artist(app)
    hub_item(app, "Random show")
    assert isinstance(app.screen, TracksScreen)
    wait_loaded(app)
    assert isinstance(app.screen, NowPlayingScreen)
    assert app.player.calls[0] == ("play", 0)


def test_venues_then_shows(app):
    open_artist(app)
    hub_item(app, "Venues")
    assert isinstance(app.screen, VenuesScreen)
    counts = [int(c) for _, c in app.screen.view.items]
    assert counts == sorted(counts, reverse=True)
    press(app, pygame.K_RETURN)
    assert isinstance(app.screen, ShowsScreen)
    assert len(app.screen.view.items) == counts[0]


def test_find_filters_as_you_type_and_opens_a_show(app):
    open_artist(app)
    hub_item(app, "Find")
    assert isinstance(app.screen, FindScreen)
    total = len(app.screen.view.items)
    type_text(app, "1977-05-08")
    assert 0 < len(app.screen.view.items) < total
    assert all(t.startswith("1977-05-08") for t, _ in app.screen.view.items)
    app.draw(pygame.Surface(T.SIZE))
    press(app, pygame.K_RETURN); wait_loaded(app)
    assert isinstance(app.screen, TracksScreen)
    assert app.screen.show.date == "1977-05-08"


def test_small_artist_gets_a_flat_list_without_year_screens(tmp_path):
    from cardchive.sources import group_shows
    few = parse_search(json.loads((FIX / "search_1977.json").read_text()))
    keep = {s.date for s in group_shows(few)[:12]}

    class Small(FakeClient):
        def search_artist(self, name):
            return [r for r in few if r.date in keep]
    a = App(client=Small(), player=FakePlayer(), cache=JsonCache(tmp_path))
    open_artist(a)
    labels = [t for t, _ in a.screen.view.items]
    assert any(l == "All shows" for l in labels) and "Browse by year" not in labels
    hub_item(a, "All shows")
    assert isinstance(a.screen, ShowsScreen)
    dates = [t.split()[0] for t, _ in a.screen.view.items]
    assert dates == sorted(dates, reverse=True)  # newest first, full dates


def test_year_with_few_shows_skips_the_month_screen(tmp_path):
    from cardchive.sources import group_shows
    recs = parse_search(json.loads((FIX / "search_1977.json").read_text()))
    first = {s.date for s in group_shows(recs)[:35]}
    other = [r for r in recs if r.date in first]
    # add enough shows in another year to keep the artist above the flat limit
    extra = [type(r)(**{**r.__dict__, "identifier": r.identifier + "x",
                        "date": "1978" + r.date[4:]}) for r in recs]

    class Mixed(FakeClient):
        def search_artist(self, name):
            return other[:] + extra
    a = App(client=Mixed(), player=FakePlayer(), cache=JsonCache(tmp_path))
    open_artist(a)
    hub_item(a, "Browse by year")
    assert [t for t, _ in a.screen.view.items] == ["1977", "1978"]
    counts = [c for _, c in a.screen.view.items]
    assert counts[0].startswith("35 ")
    press(a, pygame.K_RETURN)          # 35 shows <= 40: straight to the shows
    assert isinstance(a.screen, ShowsScreen) and a.screen.title == "1977"
    press(a, pygame.K_BACKSPACE)
    press(a, pygame.K_DOWN, pygame.K_RETURN)   # 1978 has far more: months first
    assert isinstance(a.screen, MonthsScreen)


def test_on_this_day_lists_matching_dates(app, monkeypatch):
    import datetime

    class FixedDate(datetime.date):
        @classmethod
        def today(cls):
            return cls(2026, 5, 8)
    monkeypatch.setattr("cardchive.ui.screens.datetime.date", FixedDate)
    open_artist(app)
    hub_item(app, "On this day")
    assert isinstance(app.screen, ShowsScreen)
    assert [t.split()[0] for t, _ in app.screen.view.items] == ["1977-05-08"]


def test_home_offers_discover_when_nothing_is_saved(app):
    assert app.screen.view.items == [("Discover artists", "browse")]
    app.draw(pygame.Surface(T.SIZE))
    press(app, pygame.K_RETURN)
    assert isinstance(app.screen, DiscoverScreen)
    assert [t for t, _ in app.screen.view.items] == [
        "Popular artists", "Random artist", "Browse A-Z"]


def test_discover_row_comes_after_saved_artists(app):
    open_artist(app)
    press(app, pygame.K_a)
    press(app, pygame.K_ESCAPE)
    again = App(client=FakeClient(), player=FakePlayer(), cache=app.cache)
    assert [t for t, _ in again.screen.view.items] == ["Grateful Dead", "Discover artists"]


class DiscoverClient(FakeClient):
    def popular_artists(self):
        return [Artist("Phish", 9), Artist("Grateful Dead", 5)]

    def artists_starting_with(self, letter):
        return [Artist(f"{letter}ee", 1)]


def _discover_app(tmp_path):
    a = App(client=DiscoverClient(), player=FakePlayer(), cache=JsonCache(tmp_path))
    press(a, pygame.K_RETURN)
    assert isinstance(a.screen, DiscoverScreen)
    return a


def test_discover_popular_opens_an_artist(tmp_path):
    a = _discover_app(tmp_path)
    press(a, pygame.K_RETURN); wait_loaded(a)       # Popular artists
    assert isinstance(a.screen, ArtistsScreen)
    assert [t for t, _ in a.screen.view.items] == ["Phish", "Grateful Dead"]
    press(a, pygame.K_RETURN); wait_loaded(a)
    assert isinstance(a.screen, HubScreen) and a.screen.name == "Phish"


def test_discover_random_artist_goes_straight_to_a_hub(tmp_path, monkeypatch):
    monkeypatch.setattr("cardchive.ui.screens.random.choice", lambda xs: xs[1])
    a = _discover_app(tmp_path)
    a.screen.view.sel = 1
    press(a, pygame.K_RETURN); wait_loaded(a)
    assert isinstance(a.screen, HubScreen) and a.screen.name == "Grateful Dead"
    press(a, pygame.K_BACKSPACE)                     # back lands on the menu again
    assert isinstance(a.screen, DiscoverScreen) and not a.screen.loader


def test_discover_a_to_z_lists_artists_for_a_letter(tmp_path):
    a = _discover_app(tmp_path)
    a.screen.view.sel = 2
    press(a, pygame.K_RETURN)
    assert isinstance(a.screen, LettersScreen)
    assert a.screen.view.items[0][0] == "A" and a.screen.view.items[-1][0] == "#"
    a.screen.view.sel = 6
    press(a, pygame.K_RETURN); wait_loaded(a)
    assert [t for t, _ in a.screen.view.items] == ["Gee"]
    assert a.screen.title == "Artists: G"


def test_discover_random_with_no_artists_shows_error(tmp_path):
    class Empty(DiscoverClient):
        def popular_artists(self):
            return []
    a = App(client=Empty(), player=FakePlayer(), cache=JsonCache(tmp_path))
    press(a, pygame.K_RETURN)
    a.screen.view.sel = 1
    press(a, pygame.K_RETURN); wait_loaded(a)
    assert isinstance(a.screen, DiscoverScreen) and a.screen.error == "No artists found"
