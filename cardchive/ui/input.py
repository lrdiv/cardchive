"""Keyboard -> action mapping. The only file to change for new hardware keys.

The Cardputer keyboard has no dedicated arrow keys; its fn-layer arrows are
the ; . , / keys, so those are bound alongside the desktop arrows. x/z/c are
also bound as down/left/right.
"""
import pygame

KEYMAP = {
    pygame.K_UP: "up", pygame.K_SEMICOLON: "up", pygame.K_f: "up",
    pygame.K_DOWN: "down", pygame.K_PERIOD: "down", pygame.K_x: "down",
    pygame.K_LEFT: "left", pygame.K_COMMA: "left", pygame.K_z: "left",
    pygame.K_RIGHT: "right", pygame.K_SLASH: "right", pygame.K_c: "right",
    pygame.K_PAGEUP: "pageup", pygame.K_PAGEDOWN: "pagedown",
    pygame.K_RETURN: "select", pygame.K_KP_ENTER: "select",
    pygame.K_BACKSPACE: "back", pygame.K_ESCAPE: "escape",
    pygame.K_SPACE: "pause",
    pygame.K_e: "next", pygame.K_w: "prev",
    # Transport row, labelled on screen by widgets.draw_transport
    pygame.K_4: "prev", pygame.K_5: "left", pygame.K_6: "pause",
    pygame.K_7: "right", pygame.K_8: "next",
    pygame.K_d: "vol_up", pygame.K_EQUALS: "vol_up", pygame.K_PLUS: "vol_up",
    pygame.K_MINUS: "vol_down", pygame.K_s: "vol_down",
    pygame.K_b: "bass",
    pygame.K_TAB: "nowplaying",
    pygame.K_r: "source",
    pygame.K_a: "save",
    pygame.K_q: "quit",
}


# In a text field the letters must type, so only keys that are never part of
# a name stay bound: real arrows, the fn-layer arrows (; . , / are not
# typeable there), Enter, Backspace and Esc.
TEXT_KEYMAP = {
    pygame.K_UP: "up", pygame.K_SEMICOLON: "up",
    pygame.K_DOWN: "down", pygame.K_PERIOD: "down",
    pygame.K_PAGEUP: "pageup", pygame.K_PAGEDOWN: "pagedown",
    pygame.K_RETURN: "select", pygame.K_KP_ENTER: "select",
    pygame.K_BACKSPACE: "erase", pygame.K_ESCAPE: "escape",
}
CHAR_PREFIX = "char:"


def action_for(event, text_mode: bool = False) -> "str | None":
    """Map a key event to an action name.

    In ``text_mode`` printable characters come back as ``"char:<c>"`` and
    Backspace as ``"erase"``; everything else follows TEXT_KEYMAP.
    """
    if event.type != pygame.KEYDOWN:
        return None
    if not text_mode:
        return KEYMAP.get(event.key)
    if event.key in TEXT_KEYMAP:
        return TEXT_KEYMAP[event.key]
    ch = getattr(event, "unicode", "")
    if ch and ch.isprintable():
        return CHAR_PREFIX + ch
    return None
