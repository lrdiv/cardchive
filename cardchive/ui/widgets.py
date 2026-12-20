from __future__ import annotations

from typing import List, Optional, Tuple

import math
import time

import pygame

from . import theme as T

Item = Tuple[str, str]  # (left text, right tag)


class ListView:
    def __init__(self, items: Optional[List[Item]] = None, y0: Optional[int] = None):
        self.items: List[Item] = items or []
        self.y0 = T.HEADER_H if y0 is None else y0  # top edge of the list
        self.sel = 0
        self.top = 0

    @property
    def rows(self) -> int:
        return (T.SIZE[1] - self.y0 - T.FOOTER_H) // T.ROW_H

    def set_items(self, items: List[Item], sel: int = 0) -> None:
        self.items = items
        self.move(sel - self.sel)

    def move(self, delta: int) -> None:
        if not self.items:
            return
        self.sel = max(0, min(len(self.items) - 1, self.sel + delta))
        if self.sel < self.top:
            self.top = self.sel
        elif self.sel >= self.top + self.rows:
            self.top = self.sel - self.rows + 1

    def handle(self, action: str) -> None:
        self.move({"up": -1, "down": 1, "pageup": -self.rows,
                   "pagedown": self.rows}.get(action, 0))

    def draw(self, surf, fonts: T.Fonts) -> None:
        w = T.SIZE[0]
        for r in range(self.rows):
            i = self.top + r
            if i >= len(self.items):
                break
            y = self.y0 + r * T.ROW_H
            left, tag = self.items[i]
            if i == self.sel:
                pygame.draw.rect(surf, T.SEL_BG, (0, y, w, T.ROW_H))
            tag_w = fonts.small.size(tag)[0] + 6 if tag else 0
            color = T.ACCENT if i == self.sel else T.FG
            text = T.ellipsize(fonts.body, left, w - 8 - tag_w)
            surf.blit(fonts.body.render(text, True, color), (4, y + 3))
            if tag:
                t = fonts.small.render(tag, True, T.DIM)
                surf.blit(t, (w - t.get_width() - 4, y + 5))
        if len(self.items) > self.rows:  # scroll bar
            h = T.ROW_H * self.rows
            bar_h = max(6, h * self.rows // len(self.items))
            y = self.y0 + (h - bar_h) * self.top // (len(self.items) - self.rows)
            pygame.draw.rect(surf, T.DIM, (w - 2, y, 2, bar_h))


class TextField:
    """A one-line text box. Feed it the actions from input.action_for."""

    def __init__(self, text: str = "", max_len: int = 40):
        self.text = text
        self.max_len = max_len

    def handle(self, action: str) -> bool:
        """Apply a text action; True if the text changed."""
        if action == "erase":
            if self.text:
                self.text = self.text[:-1]
                return True
        elif action.startswith("char:") and len(self.text) < self.max_len:
            self.text += action[5:]
            return True
        return False

    def draw(self, surf, fonts: T.Fonts, y: int, prompt: str = "") -> None:
        w = T.SIZE[0]
        pygame.draw.rect(surf, T.BAR_BG, (4, y, w - 8, T.ROW_H))
        shown = self.text if self.text else prompt
        color = T.FG if self.text else T.DIM
        cursor = "_" if int(time.time() * 2) % 2 == 0 else " "
        # Show the tail so the cursor never scrolls out of view.
        text = shown + (cursor if self.text or not prompt else "")
        while fonts.body.size(text)[0] > w - 20 and len(text) > 1:
            text = text[1:]
        surf.blit(fonts.body.render(text, True, color), (8, y + 3))


def draw_chrome(surf, fonts: T.Fonts, title: str, hint: str) -> None:
    w = T.SIZE[0]
    pygame.draw.rect(surf, T.BAR_BG, (0, 0, w, T.HEADER_H))
    surf.blit(fonts.body.render(T.ellipsize(fonts.body, title, w - 8), True, T.ACCENT), (4, 2))
    pygame.draw.rect(surf, T.BAR_BG, (0, T.SIZE[1] - T.FOOTER_H, w, T.FOOTER_H))
    surf.blit(fonts.small.render(T.ellipsize(fonts.small, hint, w - 8), True, T.DIM),
              (4, T.SIZE[1] - T.FOOTER_H + 2))


# (number key, centre x, icon) for Now Playing's transport row. The x values
# put each icon above its physical key. They come from the nav bar in M5Stack's
# CardputerZero template, which has one button for each of the keys 4-8:
# https://github.com/CardputerZero/template (src/view/widgets/navbar.cpp)
TRANSPORT = (("4", 54, "prev"), ("5", 109, "back"), ("6", 162, "playpause"),
             ("7", 213, "fwd"), ("8", 266, "next"))


def draw_transport(surf, fonts: T.Fonts, running: bool, playing: bool) -> None:
    """Key icons along the bottom edge. With mpv not running only play/pause
    (which replays) is lit; it shows "pause" only while audio is playing."""
    top = T.SIZE[1] - T.FOOTER_H
    cy = top + T.FOOTER_H // 2
    pygame.draw.rect(surf, T.BG, (0, top, T.SIZE[0], T.FOOTER_H))
    for label, cx, icon in TRANSPORT:
        enabled = running or icon == "playpause"
        color = T.FG if enabled else T.DIM
        pygame.draw.rect(surf, T.BAR_BG, (cx - 24, top, 48, T.FOOTER_H))
        n = fonts.small.render(label, True, T.ACCENT if enabled else T.DIM)
        surf.blit(n, (cx - 18, cy - n.get_height() // 2 + 1))

        def arrow(x, d):  # triangle centred on x, pointing left (-1) or right (1)
            pygame.draw.polygon(surf, color, [(x - 3 * d, cy - 4), (x - 3 * d, cy + 4),
                                              (x + 3 * d, cy)])

        x = cx + 3
        if icon == "prev":
            arrow(x, -1)
            pygame.draw.rect(surf, color, (x - 4, cy - 4, 2, 9))
        elif icon == "next":
            arrow(x, 1)
            pygame.draw.rect(surf, color, (x + 4, cy - 4, 2, 9))
        elif icon in ("back", "fwd"):
            d = -1 if icon == "back" else 1
            arrow(x - 4, d)
            arrow(x + 4, d)
        elif playing:  # pause bars
            pygame.draw.rect(surf, color, (x - 3, cy - 4, 2, 9))
            pygame.draw.rect(surf, color, (x + 2, cy - 4, 2, 9))
        else:
            arrow(x, 1)


def draw_spinner(surf, cx: int, cy: int, r: int = 8, color=T.ACCENT) -> None:
    """Ring of dots with a bright head that sweeps round (about 1 turn/s)."""
    n = 8
    head = int(time.monotonic() * n) % n
    for i in range(n):
        a = 2 * math.pi * i / n - math.pi / 2
        fade = 1.0 - ((head - i) % n) / n * 0.85  # head brightest, tail dim
        c = tuple(int(b + (v - b) * fade) for v, b in zip(color, T.BAR_BG))
        pygame.draw.circle(surf, c, (int(cx + r * math.cos(a)), int(cy + r * math.sin(a))), 2)


def draw_message(surf, fonts: T.Fonts, text: str, color=T.DIM) -> None:
    y = T.HEADER_H + 30
    for line in _wrap(fonts.body, text, T.SIZE[0] - 16)[:4]:
        t = fonts.body.render(line, True, color)
        surf.blit(t, ((T.SIZE[0] - t.get_width()) // 2, y))
        y += T.ROW_H


def _wrap(font, text: str, width: int) -> List[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if font.size(trial)[0] <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    return lines + ([cur] if cur else [])
