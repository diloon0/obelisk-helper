"""The "Offline Gains" window the game opens with after it was closed for a few minutes. It darkens everything beside the Main
menu, so neither the game's place nor the gem count can be found the usual way, and nothing goes on until Confirm is tapped, and then Close
on a second page that says what was gained (Dec 31). Its two ticks (use up items, use up drone fuel) are never touched."""
import numpy as np
import event_collector as ec
import hud, menus

SPLIT = 0.4522         # the darkened part: this share of the game's width, from the left
BRIGHTER = 5.4         # by how much everything there is darkened


def layout(img):
    """Where the game is, worked out from the part of its top bar that isn't darkened, or None."""
    cv = ec._find_mauve(img)
    if not cv:
        return None
    x, y, s = cv
    right = x + s * ec.REF_CW
    wide = (right - x) / (1 - SPLIT)
    return ec.Layout((int(round(right - wide)), y, wide / ec.REF_CW))


def showing(img):
    """-> (Layout, the button that's there: "offline_confirm" or "offline_close"), or (None, "") if that window isn't open."""
    L = layout(img)
    return next(((L, b) for b in ("offline_confirm", "offline_close") if L and menus.BUTTONS[b][1].ok(img, L)), (None, ""))


def gems(img, L, D):
    """The gem count behind it -> int or None."""
    x0, y0, x1, y1 = L.box(hud.GEM_BOX)
    m = int(20 * L.s)
    im = np.zeros_like(img)
    part = np.s_[max(0, y0 - m):y1 + m, max(0, x0 - m):x1 + m]
    im[part] = np.clip(img[part].astype(np.float32) * BRIGHTER, 0, 255).astype(np.uint8)
    return hud.read_gems(im, L, D)
