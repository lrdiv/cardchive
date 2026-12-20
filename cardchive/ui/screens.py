from __future__ import annotations

import threading
from typing import Any, Callable, List, Optional

import datetime
import random
import string

from ..archive import Artist, Track
from ..cache import (add_recent, load_artist, load_popular, recent_artists,
                     saved_artists, toggle_saved)
from ..player import PlayerError
from ..sources import (FLAT_MAX, YEAR_FLAT_MAX, Show, by_venue, by_year,
                       classify, filter_shows, group_shows, on_this_day,
                       pick_random, top_rated)
from . import theme as T
from .input import CHAR_PREFIX
from .widgets import (ListView, TextField, draw_chrome, draw_message,
                      draw_spinner, draw_transport)

KIND_TAG = {"sbd": "SBD", "matrix": "MTX", "aud": "AUD", "unknown": ""}
MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")


class Loader:
    """Run a blocking call on a thread; the UI polls .done each frame."""

    def __init__(self, fn: Callable[[], Any]):
        self.done = False
        self.result: Any = None
        self.error: Optional[str] = None
        threading.Thread(target=self._run, args=(fn,), daemon=True).start()

    def _run(self, fn):
        try:
            self.result = fn()
        except Exception as e:  # network, parse, etc: show, don't crash
            self.error = str(e) or e.__class__.__name__
        self.done = True


class Screen:
    title = ""
    hint = ""

    def update(self, app) -> None: ...
    def handle(self, action: str, app) -> None: ...
    def draw(self, surf, app) -> None: ...


class ListScreen(Screen):
    """Shared plumbing: optional loader -> ListView, with loading/error states."""

    def __init__(self):
        self.view = ListView()
        self.loader: Optional[Loader] = None
        self.error: Optional[str] = None

    def start_loading(self, fn: Callable[[], Any]) -> None:
        self.error = None
        self.loader = Loader(fn)

    def on_loaded(self, result: Any) -> None: ...

    def update(self, app) -> None:
        if self.loader and self.loader.done:
            ld, self.loader = self.loader, None
            if ld.error:
                self.error = ld.error
            else:
                self.on_loaded(ld.result)

    def on_select(self, app) -> None: ...

    def handle(self, action, app):
        if self.loader or self.error:
            if action == "back":
                app.pop()
            return
        if action == "select":
            self.on_select(app)
        elif action == "back":
            app.pop()
        else:
            self.view.handle(action)

    def draw(self, surf, app):
        draw_chrome(surf, app.fonts, self.title, self.hint)
        if self.loader:
            draw_message(surf, app.fonts, "Loading…")
            draw_spinner(surf, T.SIZE[0] // 2, T.HEADER_H + 30 + T.ROW_H + 14)
        elif self.error:
            draw_message(surf, app.fonts, f"Error: {self.error}", T.ERR)
        elif not self.view.items:
            draw_message(surf, app.fonts, "Nothing here")
        else:
            self.view.draw(surf, app.fonts)


class TextScreen(ListScreen):
    """A list under a one-line text field. Letters type; see input.TEXT_KEYMAP."""
    text_mode = True
    prompt = ""

    def __init__(self):
        super().__init__()
        self.field = TextField()
        self.view = ListView(y0=T.HEADER_H + T.ROW_H + 6)

    def on_text(self) -> None:
        """Called whenever the text changes."""

    def handle(self, action, app):
        if self.loader or self.error:
            if action in ("back", "escape"):
                app.pop()
            return
        if action in ("erase",) or action.startswith(CHAR_PREFIX):
            if self.field.handle(action):
                self.on_text()
        elif action == "select":
            self.on_select(app)
        elif action == "back":
            app.pop()
        else:
            self.view.handle(action)

    def draw(self, surf, app):
        draw_chrome(surf, app.fonts, self.title, self.hint)
        self.field.draw(surf, app.fonts, T.HEADER_H + 2, self.prompt)
        if self.loader:
            draw_message(surf, app.fonts, "Loading…")
            draw_spinner(surf, T.SIZE[0] // 2, T.HEADER_H + 30 + T.ROW_H + 14)
        elif self.error:
            draw_message(surf, app.fonts, f"Error: {self.error}", T.ERR)
        elif self.view.items:
            self.view.draw(surf, app.fonts)


class HomeScreen(TextScreen):
    """Pick an artist: type a name and press Enter, or choose a saved/recent one."""
    title = "Cardchive"
    hint = "Type a name, Enter search  Esc quit"
    prompt = "Search artists…"

    def __init__(self, app):
        super().__init__()
        self.results: Optional[List[Artist]] = None
        self.names: List[Optional[str]] = []  # artist behind each row; None = Discover
        self.query = ""              # the text the current results are for
        self._show_defaults(app)

    def _show_defaults(self, app) -> None:
        saved = saved_artists(app.cache)
        recent = [n for n in recent_artists(app.cache) if n not in saved]
        rows = [(n, "saved") for n in saved] + [(n, "recent") for n in recent]
        self.names = [n for n, _ in rows] + [None]
        rows.append(("Discover artists", "browse"))  # for anyone with no name in mind
        self.view.set_items(rows)
        self.view.sel = self.view.top = 0
        self.results = None
        self.hint = "Enter open  Type to search  Esc quit"

    def on_text(self):
        if self.results is not None:   # results are stale once the text changes
            self.results = None
            self._pending_reset = True

    def update(self, app):
        if getattr(self, "_pending_reset", False):
            self._pending_reset = False
            self._show_defaults(app)
        super().update(app)

    def on_loaded(self, artists):
        self.results = artists
        self.names = [a.name for a in artists]
        self.view.set_items([(a.name, "") for a in artists])  # counts are sampled: not shown
        self.view.sel = self.view.top = 0
        self.hint = "Enter open  Type to search again"

    def on_select(self, app):
        text = self.field.text.strip()
        if self.results is None and text:
            self.query = text
            self.start_loading(lambda: app.client.search_artists(text))
            return
        if self.names:
            name = self.names[self.view.sel]
            app.push(DiscoverScreen() if name is None else HubScreen(name, app))
        elif self.results is not None and not self.results:
            self.error = "No artists found"

    def handle(self, action, app):
        if self.error and (action == "erase" or action.startswith(CHAR_PREFIX)):
            self.error = None   # typing dismisses "no artists found"
        super().handle(action, app)



class ArtistsScreen(ListScreen):
    """A list of artists loaded on a thread; Enter opens the artist."""
    hint = "Enter open  Bksp back"

    def __init__(self, title: str, fetch: Callable[[], List[Artist]]):
        super().__init__()
        self.title = title
        self.names: List[str] = []
        self.start_loading(fetch)

    def on_loaded(self, artists):
        self.names = [a.name for a in artists]
        self.view.set_items([(n, "") for n in self.names])  # counts are sampled

    def on_select(self, app):
        app.push(HubScreen(self.names[self.view.sel], app))


class DiscoverScreen(ListScreen):
    """Ways to find an artist without knowing a name."""
    title = "Discover artists"
    hint = "Enter open  Bksp back"

    def __init__(self):
        super().__init__()
        self.picking = False   # "Random artist" is waiting on the popular list
        self.entries = [
            ("Popular artists", "", self._popular),
            ("Random artist", "", self._random),
            ("Browse A-Z", "", self._letters),
        ]
        self.view.set_items([(label, tag) for label, tag, _ in self.entries])

    def _popular(self, app):
        app.push(ArtistsScreen("Popular artists",
                               lambda: load_popular(app.client, app.cache)))

    def _random(self, app):
        self.picking = True
        self.start_loading(lambda: load_popular(app.client, app.cache))

    def _letters(self, app):
        app.push(LettersScreen())

    def on_loaded(self, artists):
        if self.picking and artists:
            self.picked = random.choice(artists).name
        elif self.picking:
            self.error = "No artists found"
        self.picking = False

    def update(self, app):
        self.picked = None
        super().update(app)
        if self.picked:
            app.push(HubScreen(self.picked, app))

    def on_select(self, app):
        self.entries[self.view.sel][2](app)


class LettersScreen(ListScreen):
    """A-Z (and # for digits): artists whose name starts with the letter."""
    title = "Browse A-Z"
    hint = "Enter open  Bksp back"

    def __init__(self):
        super().__init__()
        self.letters = list(string.ascii_uppercase) + ["#"]
        self.view.set_items([(c, "") for c in self.letters])

    def on_select(self, app):
        c = self.letters[self.view.sel]
        app.push(ArtistsScreen(f"Artists: {c}",
                               lambda: app.client.artists_starting_with(c)))


class HubScreen(ListScreen):
    """Everything you can do with one artist."""
    hint = "Enter open  A save  Bksp back"

    def __init__(self, name: str, app):
        super().__init__()
        self.name = name
        self.title = name
        self.shows: List[Show] = []
        self.entries: List[tuple] = []   # (label, tag, callback)
        self.start_loading(lambda: group_shows(load_artist(app.client, app.cache, name)))
        add_recent(app.cache, name)

    def on_loaded(self, shows):
        self.shows = shows
        n = len(shows)
        today = datetime.date.today()
        flat = n <= FLAT_MAX
        self.entries = [
            ("Top rated", str(len(top_rated(shows))), self._top),
            ("Random show", "", self._random),
            (f"On this day  {today.month:02d}-{today.day:02d}",
             str(len(on_this_day(shows, today.month, today.day))), self._today),
            ("All shows" if flat else "Browse by year", str(n),
             self._all if flat else self._years),
            ("Venues", str(len(by_venue(shows))), self._venues),
            ("Find…", "", self._find),
        ]
        self.view.set_items([(label, tag) for label, tag, _ in self.entries])

    # menu actions -----------------------------------------------------
    def _top(self, app):
        app.push(ShowsScreen("Top rated", top_rated(self.shows), full_date=True))

    def _random(self, app):
        show = pick_random(self.shows)
        if show:
            app.push(TracksScreen(show, app, autoplay=True))

    def _today(self, app):
        t = datetime.date.today()
        app.push(ShowsScreen(f"On this day {t.month:02d}-{t.day:02d}",
                             on_this_day(self.shows, t.month, t.day), full_date=True))

    def _all(self, app):
        app.push(ShowsScreen(self.name, list(reversed(self.shows)), full_date=True))

    def _years(self, app):
        app.push(YearsScreen(self.name, self.shows))

    def _venues(self, app):
        app.push(VenuesScreen(self.shows))

    def _find(self, app):
        app.push(FindScreen(self.shows))

    def on_select(self, app):
        self.entries[self.view.sel][2](app)

    def handle(self, action, app):
        if action == "save" and not self.loader and not self.error:
            saved = toggle_saved(app.cache, self.name)
            self.hint = "Saved" if saved else "Removed from saved"
            return
        super().handle(action, app)


class YearsScreen(ListScreen):
    """Years with shows. Years that hold few shows skip the month screen."""
    hint = "Enter open  Bksp back"

    def __init__(self, name: str, shows: List[Show]):
        super().__init__()
        self.title = name
        self.years = sorted(by_year(shows).items())
        self.view.set_items([(str(y), f"{len(v)} show{'s' if len(v) != 1 else ''}")
                             for y, v in self.years])

    def on_select(self, app):
        year, shows = self.years[self.view.sel]
        if len(shows) <= YEAR_FLAT_MAX:
            app.push(ShowsScreen(str(year), shows))
        else:
            app.push(MonthsScreen(year, shows))


class MonthsScreen(ListScreen):
    """The months of a year that have shows, with a show count for each."""
    hint = "Enter open  Bksp back"

    def __init__(self, year: int, shows: List[Show]):
        super().__init__()
        self.year = year
        self.title = str(year)
        by_month: dict = {}
        for sh in shows:
            m = int(sh.date[5:7])
            if 1 <= m <= 12:
                by_month.setdefault(m, []).append(sh)
        self.months: List[tuple] = sorted(by_month.items())  # empty months stay hidden
        self.view.set_items([
            (MONTHS[m - 1], f"{len(v)} show{'s' if len(v) != 1 else ''}")
            for m, v in self.months])

    def on_select(self, app):
        m, shows = self.months[self.view.sel]
        app.push(ShowsScreen(f"{MONTHS[m - 1]} {self.year}", shows))


def _show_row(s: Show, full_date: bool) -> tuple:
    tag = KIND_TAG[classify(s.best)]
    if s.rating:
        tag = f"{tag} {s.rating:.1f}".strip()
    return (f"{s.date if full_date else s.date[5:]}  {s.place}", tag)


class ShowsScreen(ListScreen):
    hint = "Enter open  Bksp back"

    def __init__(self, title: str, shows: List[Show], full_date: bool = False):
        super().__init__()
        self.title = title
        self.shows = shows
        self.view.set_items([_show_row(s, full_date) for s in shows])

    def on_select(self, app):
        app.push(TracksScreen(self.shows[self.view.sel], app))


class VenuesScreen(ListScreen):
    title = "Venues"
    hint = "Enter open  Bksp back"

    def __init__(self, shows: List[Show]):
        super().__init__()
        self.venues = by_venue(shows)
        self.view.set_items([(v, str(len(ss))) for v, ss in self.venues])

    def on_select(self, app):
        venue, shows = self.venues[self.view.sel]
        app.push(ShowsScreen(venue, shows, full_date=True))


class FindScreen(TextScreen):
    """Type to narrow every show by date, venue or city."""
    title = "Find"
    hint = "Type to filter  Enter open  Esc back"
    prompt = "date, venue or city…"

    def __init__(self, shows: List[Show]):
        super().__init__()
        self.all = shows
        self.shown: List[Show] = []
        self.on_text()

    def on_text(self):
        # Newest first, capped so a one-letter filter stays quick to draw.
        self.shown = list(reversed(filter_shows(self.all, self.field.text)))[:200]
        self.view.set_items([_show_row(s, True) for s in self.shown])
        self.view.sel = self.view.top = 0

    def on_select(self, app):
        if self.shown:
            app.push(TracksScreen(self.shown[self.view.sel], app))


class TracksScreen(ListScreen):
    hint = "Enter play  R source  Bksp back"

    def __init__(self, show: Show, app, autoplay: bool = False):
        super().__init__()
        self.show = show
        self.sources = [show.best] + list(show.alternates)
        self.src = 0
        self.tracks: List[Track] = []
        self.autoplay = autoplay  # start track 1 as soon as the list loads
        self._load(app)

    def _load(self, app):
        rec = self.sources[self.src]
        self.title = f"{self.show.date} {KIND_TAG[classify(rec)]}".strip()
        self.view.set_items([])
        self.start_loading(lambda: app.client.tracks(rec.identifier))

    def on_loaded(self, tracks):
        self.tracks = tracks
        self.view.set_items([(f"{t.number}. {t.title}", T.fmt_time(t.length))
                             for t in tracks])

    def update(self, app):
        super().update(app)
        if self.autoplay and not self.loader:
            self.autoplay = False
            if self.tracks and not self.error:
                self.view.sel = 0
                self.on_select(app)

    def handle(self, action, app):
        if action == "source" and not self.loader and len(self.sources) > 1:
            self.src = (self.src + 1) % len(self.sources)
            self._load(app)
        else:
            super().handle(action, app)

    def on_select(self, app):
        rec = self.sources[self.src]
        try:
            app.player.play(self.tracks, start=self.view.sel)
        except PlayerError as e:
            self.error = str(e)
            return
        app.now_playing_info = (self.show, rec)
        app.push(NowPlayingScreen())


class NowPlayingScreen(Screen):
    title = "Now Playing"
    hint = "+/- vol  B bass {}  Bksp back"

    def handle(self, action, app):
        p = app.player
        if action == "bass":
            app.set_bass(not p.bass)
            return
        if action != "back" and not p.running:
            if action in ("pause", "select"):
                self._replay(app)
            return  # transport keys do nothing once mpv has exited
        try:
            if action == "back":
                app.pop()
            elif action == "pause":
                p.toggle_pause()
            elif action == "left":
                p.seek(-10)
            elif action == "right":
                p.seek(10)
            elif action == "next":
                p.next()
            elif action == "prev":
                p.prev()
            elif action == "up" or action == "vol_up":
                p.volume(5)
            elif action == "down" or action == "vol_down":
                p.volume(-5)
            elif action == "select":
                p.toggle_pause()
        except (PlayerError, OSError):
            pass  # mpv went away; the status line shows it
        app.poll_status()

    def _replay(self, app):
        """Restart after the playlist ended (from the top) or mpv died (from
        the track that was playing)."""
        p = app.player
        start = 0 if p.finished else min(app.status.get("index", 0) or 0,
                                         len(p.tracks) - 1)
        try:
            p.play(list(p.tracks), start=start)
            app.status = {}
        except PlayerError:
            pass  # stays on the stopped screen

    def draw(self, surf, app):
        import pygame
        f, w = app.fonts, T.SIZE[0]
        ended = app.player.finished
        draw_chrome(surf, f, self.title, "")
        # the footer holds the transport icons, so the hint sits in the body
        hint = f.small.render(
            self.hint.format("on" if app.player.bass else "off")
            if app.player.running else "Enter replay  Bksp back", True, T.DIM)
        surf.blit(hint, ((w - hint.get_width()) // 2, T.HEADER_H + 74))
        draw_transport(surf, f, app.player.running,
                       app.player.running and not app.status.get("paused"))
        st, tracks = dict(app.status), app.player.tracks
        if ended and tracks:  # the last poll can be up to half a second stale
            st["index"] = len(tracks) - 1
            st["position"] = st["duration"] = st.get("duration") or 1.0
        info = app.now_playing_info
        idx = st.get("index", 0) or 0
        track = tracks[idx] if 0 <= idx < len(tracks) else None
        y = T.HEADER_H + 6
        title = track.title if track else "—"
        surf.blit(f.body.render(T.ellipsize(f.body, title, w - 12), True, T.ACCENT), (6, y))
        if info:
            show, rec = info
            sub = f"{show.date}  {show.place}"
            surf.blit(f.small.render(T.ellipsize(f.small, sub, w - 12), True, T.FG), (6, y + 20))
            meta = f"track {idx + 1}/{len(tracks)}  {KIND_TAG[classify(rec)]}"
            surf.blit(f.small.render(meta, True, T.DIM), (6, y + 34))
        # progress bar
        pos, dur = st.get("position", 0.0), st.get("duration", 0.0)
        by = T.SIZE[1] - T.FOOTER_H - 34
        pygame.draw.rect(surf, T.BAR_BG, (6, by, w - 12, 6))
        if dur > 0:
            pygame.draw.rect(surf, T.BAR, (6, by, int((w - 12) * min(1.0, pos / dur)), 6))
        surf.blit(f.small.render(f"{T.fmt_time(pos)} / {T.fmt_time(dur)}", True, T.FG), (6, by + 10))
        starting = getattr(app.player, "starting", False)
        spin = False
        if starting:
            state, color = "starting mpv", T.ACCENT
            spin = True
        elif ended:
            state, color = "finished", T.ACCENT
        elif not app.player.running:
            err = getattr(app.player, "error", None)
            state = f"{err} - Enter to retry" if err else "mpv stopped - Enter to resume"
            color = T.ERR
        elif getattr(app.player, "stalled", False):
            state, color = "mpv not responding...", T.ERR
        elif st.get("buffering"):
            state, color = "buffering…", T.ACCENT
            spin = True
        elif st.get("paused"):
            state, color = "paused", T.ACCENT
        else:
            state, color = "playing", T.FG
        if starting or not app.player.running or getattr(app.player, "stalled", False):
            label = state
        else:
            label = f"{state}  vol {int(st.get('volume', 100) or 0)}"
        s = f.small.render(T.ellipsize(f.small, label, w - 12), True, color)
        surf.blit(s, (w - s.get_width() - 6, by + 10))
        if spin:
            draw_spinner(surf, w - s.get_width() - 18, by + 16, 5, color)
