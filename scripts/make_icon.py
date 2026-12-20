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
BG, GOLD, WHITE = (14, 14, 18), (232, 178, 60), (240, 240, 245)

pygame.init()
surf = pygame.Surface((S, S), pygame.SRCALPHA)
pygame.draw.rect(surf, BG, (0, 0, S, S), border_radius=9)
pygame.draw.rect(surf, GOLD, (0, 0, S, S), width=2, border_radius=9)
# lightning bolt
bolt = [(27, 6), (13, 27), (22, 27), (19, 42), (35, 20), (26, 20), (31, 6)]
pygame.draw.polygon(surf, GOLD, bolt)
pygame.draw.polygon(surf, WHITE, bolt, width=1)
pygame.image.save(surf, OUT)
print("wrote", OUT, surf.get_size())
