from __future__ import annotations

import signal
from typing import List, Optional

import pygame

from ..archive import ArchiveClient
from ..async_player import AsyncPlayer
from ..cache import JsonCache
from ..player import PlayerError
from . import theme as T
from .input import action_for
from .screens import HomeScreen, NowPlayingScreen, Screen


class App:
    def __init__(self, client: Optional[ArchiveClient] = None,
                 player: Optional[AsyncPlayer] = None,
                 cache: Optional[JsonCache] = None):
        pygame.init()
        self.fonts = T.Fonts()
        self.client = client or ArchiveClient()
        self.cache = cache or JsonCache()
        self.player = player  # created lazily so a missing mpv isn't fatal
        self.player_error: Optional[str] = None
        if self.player is None:
            try:
                self.player = AsyncPlayer()
            except PlayerError as e:
                self.player_error = str(e)
                self.player = _NoPlayer(self.player_error)
        saved = self.cache.get("settings", allow_stale=True)  # never expires
        self.player.set_bass(isinstance(saved, dict) and saved.get("bass") is True)
        self.stack: List[Screen] = [HomeScreen(self)]
        self.status: dict = {}
        self.now_playing_info = None
        self.running = True

    # -- navigation --------------------------------------------------------
    def push(self, screen: Screen) -> None:
        self.stack.append(screen)

    def pop(self) -> None:
        if len(self.stack) > 1:
            self.stack.pop()

    @property
    def screen(self) -> Screen:
        return self.stack[-1]

    # -- settings ----------------------------------------------------------
    def set_bass(self, on: bool) -> None:
        self.player.set_bass(on)
        self.cache.set("settings", {"bass": on})

    # -- per-frame ---------------------------------------------------------
    def poll_status(self) -> None:
        """Copy the player's latest status snapshot (never blocks)."""
        if self.player.running:
            self.status = self.player.status()

    def handle_event(self, event) -> None:
        if event.type == pygame.QUIT:
            self.running = False
            return
        action = action_for(event, getattr(self.screen, "text_mode", False))
        if action == "quit":
            self.running = False
        elif action == "escape":
            # Back out of a screen; from the top-level list, leave the app
            # (launcher apps are expected to exit on Esc). Backspace at the
            # root does nothing, so a stray press can't close the app.
            if len(self.stack) > 1:
                self.screen.handle("back", self)
            else:
                self.running = False
        elif action == "nowplaying":
            if self.player.running and not isinstance(self.screen, NowPlayingScreen):
                self.push(NowPlayingScreen())
        elif action:
            self.screen.handle(action, self)

    def update(self) -> None:
        self.screen.update(self)
        if isinstance(self.screen, NowPlayingScreen):
            self.poll_status()

    def draw(self, surf) -> None:
        surf.fill(T.BG)
        self.screen.draw(surf, self)

    def shutdown(self) -> None:
        try:
            getattr(self.player, "close", self.player.stop)()
        except Exception:
            pass
        pygame.quit()

    def _on_signal(self, signum, frame) -> None:
        self.running = False  # leave the loop so shutdown() stops mpv

    # -- main loop ---------------------------------------------------------
    def run(self, scale: int = 4, fullscreen: bool = False) -> None:
        flags = pygame.FULLSCREEN if fullscreen else 0
        size = (0, 0) if fullscreen else (T.SIZE[0] * scale, T.SIZE[1] * scale)
        window = pygame.display.set_mode(size, flags)
        pygame.display.set_caption("Cardchive")
        canvas = pygame.Surface(T.SIZE)
        clock = pygame.time.Clock()
        for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, self._on_signal)
        try:
            while self.running:
                for event in pygame.event.get():
                    self.handle_event(event)
                self.update()
                self.draw(canvas)
                ww, wh = window.get_size()
                k = min(ww / T.SIZE[0], wh / T.SIZE[1])
                scaled = pygame.transform.scale(
                    canvas, (int(T.SIZE[0] * k), int(T.SIZE[1] * k)))
                window.fill((0, 0, 0))
                window.blit(scaled, ((ww - scaled.get_width()) // 2,
                                     (wh - scaled.get_height()) // 2))
                pygame.display.flip()
                clock.tick(30)
        finally:
            self.shutdown()


class _NoPlayer:
    """Stand-in when mpv is missing: browsing works, playing shows the error."""
    running = False
    finished = False
    crashed = False
    stalled = False
    error = None
    bass = False
    tracks: list = []

    def __init__(self, msg: str):
        self.msg = msg

    def play(self, *a, **k):
        raise PlayerError(self.msg)

    def set_bass(self, on):
        pass

    def stop(self):
        pass
