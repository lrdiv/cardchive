"""Generate packaging/icon.png (48x48 RGBA, the size the official examples use).

    .venv/bin/python scripts/make_icon.py

Plain geometric design on purpose: no band logos or artwork.
"""
import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame

OUT = sys.argv[1] if len(sys.argv) > 1 else "packaging/icon.png"
S = 48
BG, GOLD = (14, 14, 18), (232, 178, 60)
GREEN, GREEN_D = (120, 200, 90), (70, 140, 65)

pygame.init()
K = 4  # supersample, then smooth-scale down for clean edges
big = pygame.Surface((S * K, S * K), pygame.SRCALPHA)
pygame.draw.rect(big, BG, (0, 0, S * K, S * K), border_radius=9 * K)
pygame.draw.rect(big, GOLD, (0, 0, S * K, S * K), width=2 * K, border_radius=9 * K)


def stalk(x0, x1, top, width, color):
    """A slightly curved blade from the bottom (x0) up to (x1, top)."""
    pts = []
    for i in range(21):
        t = i / 20
        x = x0 + (x1 - x0) * (t * t * (3 - 2 * t))
        y = 42 - (42 - top) * t
        pts.append((x * K, y * K))
    pygame.draw.lines(big, color, False, pts, int(width * K))
    pygame.draw.circle(big, color, pts[0], int(width * K / 2))
    pygame.draw.circle(big, color, pts[-1], int(width * K / 2))
    return pts[-1]


stalk(19, 12, 15, 3, GREEN_D)
stalk(29, 36, 16, 3, GREEN_D)
stalk(22, 17, 10, 3, GREEN)
stalk(26, 31, 11, 3, GREEN)
stalk(24, 24, 8, 3.4, GREEN)
# tie band around the bundle
pygame.draw.rect(big, GOLD, (16 * K, 33 * K, 16 * K, 3 * K), border_radius=K)

surf = pygame.transform.smoothscale(big, (S, S))
pygame.image.save(surf, OUT)
print("wrote", OUT, surf.get_size())
