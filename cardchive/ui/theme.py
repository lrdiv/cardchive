import os

import pygame

SIZE = (320, 170)  # logical resolution: the CardputerZero's 1.9" 320x170 LCD
# Colour schemes. Try one with `CARDCHIVE_THEME=ocean just run`.
SCHEMES = {
    # name:   BG,            FG,              DIM,             ACCENT,         SEL_BG,        BAR_BG,        BAR,            ERR
    "dead":   ((14, 14, 18), (230, 230, 235), (130, 130, 148), (232, 178, 60), (64, 28, 36),  (40, 40, 52),  (200, 50, 60),  (255, 120, 110)),
    "ocean":  ((8, 16, 28),  (222, 235, 245), (110, 135, 160), (80, 200, 220), (20, 52, 82),  (28, 44, 64),  (60, 160, 200), (255, 130, 120)),
    "forest": ((12, 18, 14), (225, 235, 225), (115, 140, 120), (150, 210, 90), (28, 58, 38),  (30, 46, 36),  (110, 180, 70), (255, 130, 110)),
    "amber":  ((10, 8, 4),   (255, 190, 90),  (150, 105, 45),  (255, 220, 130),(70, 44, 10),  (44, 30, 12),  (230, 140, 30), (255, 110, 80)),
    "paper":  ((244, 240, 230),(40, 36, 32),  (130, 122, 110), (176, 78, 40),  (226, 208, 180),(214, 206, 190),(176, 78, 40), (190, 40, 40)),
}
DEFAULT_SCHEME = "amber"
SCHEME = os.environ.get("CARDCHIVE_THEME", DEFAULT_SCHEME).strip().lower()
if SCHEME not in SCHEMES:
    SCHEME = DEFAULT_SCHEME
BG, FG, DIM, ACCENT, SEL_BG, BAR_BG, BAR, ERR = SCHEMES[SCHEME]
HEADER_H, FOOTER_H, ROW_H = 20, 14, 22


class Fonts:
    def __init__(self):
        self.body = pygame.font.Font(None, 26)
        self.small = pygame.font.Font(None, 18)


def ellipsize(font, text: str, width: int) -> str:
    if font.size(text)[0] <= width:
        return text
    while text and font.size(text + "…")[0] > width:
        text = text[:-1]
    return text + "…"


def fmt_time(sec: float) -> str:
    sec = int(max(0, sec))
    return f"{sec // 60}:{sec % 60:02d}"
