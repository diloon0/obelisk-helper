"""Floor auto-bomber: finds the mine's bomb menu, the bomb icons, which bomb is selected and the
Fire button - all by picture (templates/nav/bomb_*.png, cut at layout scale chores.TPL_S).

Bomb icons are matched on their artwork only (the count in the corner changes and is drawn white,
green or yellow). The selected bomb has a yellow frame. The Fire button can be switched to
"Fire All" by the small red mode button next to it (a mushroom cloud; the rabbit means single
fire). The bomber only presses a plain "Fire" button: if Fire All is on, it first taps the mode
button - only where the mushroom-cloud picture is recognised - until the rabbit shows.
"""
import cv2
import numpy as np
import chores

BOMB_AREA = (255, 640, 910, 1060)        # the bomb menu, when it's open (reference layout)
MENU_BTN_AREA = (745, 825, 855, 945)     # the bomb-pot button that opens/closes the menu
# the two rows of bomb slots only. Below them the selected bomb's icon is shown again, bigger, with its
# name: on the desktop (Dec 21) that copy matched slightly better than the slot itself, so the yellow
# "selected" frame was looked for there, never seen, and Battery/Cherry were "not selected".
GRID_AREA = (255, 640, 910, 890)
RING = (-8, -6, 62, 66)                  # a bomb slot's frame, from its artwork's top-left (px at TPL_S)

# key -> (name shown on the Controls tab, template)
BOMBS = {"transmuter": ("Transmuter Bomb", "bomb_transmuter"),
         "plenty": ("Bomb of Plenty", "bomb_plenty"),
         "gem": ("Gem Bomb", "bomb_gem"),
         "purple": ("Infinity Bomb", "bomb_purple"),     # the purple one, 6th in the second row
         "d20": ("D20 Bomb", "bomb_d20"),                # top row, 4th
         "battery": ("Battery Bomb", "bomb_battery"),    # top row, 3rd
         "cherry": ("Cherry Bomb", "bomb_cherry"),       # top row, 2nd
         "basic": ("Basic Bomb", "bomb_basic")}          # second row, 1st

# what the floor bomber can fire: one bomb of a kind, or every Basic Bomb at once (Fire All)
FLOOR_CHOICES = {k: n for k, (n, _) in BOMBS.items()}
FLOOR_CHOICES["basic_all"] = "All Basic Bombs"

# the timed "fire all bombs" chore: every one of these, all at once (Fire All), in this order
BARRAGE = ["purple", "d20", "battery", "cherry", "gem"]


def find_bomb(img, L, key):
    """-> (score, top-left) of a bomb's icon in the open menu."""
    return chores.find(img, L, BOMBS[key][1], GRID_AREA)


def menu_open(img, L):
    """The menu is open if any known bomb icon is showing."""
    return any(find_bomb(img, L, k)[0] >= 0.9 for k in BOMBS)


def _pot(img, L, name):
    """Masked match of the bomb-pot button: only the pot's own pixels count (templates/nav/
    <name>_mask.png), so whatever rocks or floors are behind it don't matter. -> (score, centre)."""
    t = chores.tpl(name, L.s)
    m = chores.tpl(name + "_mask", L.s)
    if t is None or m is None:
        return 0.0, None
    m = cv2.cvtColor(m, cv2.COLOR_BGR2GRAY)
    x0, y0, x1, y1 = L.box(MENU_BTN_AREA)
    x0, y0 = max(0, x0), max(0, y0)
    reg = img[y0:y1, x0:x1]
    if reg.shape[0] < t.shape[0] or reg.shape[1] < t.shape[1]:
        return 0.0, None
    r = np.nan_to_num(cv2.matchTemplate(reg, t, cv2.TM_CCOEFF_NORMED, mask=m), nan=0.0, posinf=0.0, neginf=0.0)
    _, mx, _, loc = cv2.minMaxLoc(r)
    return float(mx), (x0 + loc[0] + t.shape[1] // 2, y0 + loc[1] + t.shape[0] // 2)


def menu_button(img, L):
    """-> (centre, 'open' | 'closed') of the bomb-pot button, or (None, None). It's a black pot
    while the menu is open and a grey pot with a lit fuse while it's closed."""
    o, op = _pot(img, L, "bomb_menu_open")
    c, cp = _pot(img, L, "bomb_menu_closed")
    if max(o, c) < 0.8 or abs(o - c) < 0.2:
        return None, None
    return (op, "open") if o > c else (cp, "closed")


def bomb_tap_point(img, L, key):
    sc, loc = find_bomb(img, L, key)
    if sc < 0.9:
        return None
    t = chores.tpl(BOMBS[key][1], L.s)
    return loc[0] + t.shape[1] // 2, loc[1] + t.shape[0] // 2


def selected(img, L, key):
    """True if this bomb's slot has the yellow 'selected' frame."""
    sc, (x, y) = find_bomb(img, L, key)
    if sc < 0.9:
        return False
    k = L.s / chores.TPL_S
    x0, y0, x1, y1 = (int(round(v * k)) for v in RING)
    ring = img[max(0, y + y0):y + y1, max(0, x + x0):x + x1]
    if ring.size == 0:
        return False
    hsv = cv2.cvtColor(ring, cv2.COLOR_BGR2HSV)
    m = (hsv[..., 0] >= 15) & (hsv[..., 0] <= 35) & (hsv[..., 1] > 120) & (hsv[..., 2] > 150)
    b = max(2, int(round(4 * k)))
    border = np.zeros(m.shape, bool)
    border[:b, :] = border[-b:, :] = True
    border[:, :b] = border[:, -b:] = True
    return float(m[border].mean()) > 0.15


def fire_button(img, L):
    """-> (tap point or None, 'fire' | 'fire_all' | 'fire_slow' | None). Only a plain Fire button gets a point."""
    f, floc = chores.find(img, L, "bomb_fire", BOMB_AREA)
    a, _ = chores.find(img, L, "bomb_fire_all", BOMB_AREA)
    w, _ = chores.find(img, L, "bomb_fire_slow", BOMB_AREA)
    if w >= 0.85 and w > max(a, f):
        return None, "fire_slow"
    if a >= 0.85 and a > f:
        return None, "fire_all"
    if f >= 0.9 and f > max(a, w) + 0.1:
        t = chores.tpl("bomb_fire", L.s)
        return (floc[0] + t.shape[1] // 2, floc[1] + t.shape[0] // 2), "fire"
    return None, None


def fire_mode(img, L):
    """-> (centre of the fire-mode button, 'single' | 'all' | 'slow') or (None, None) if not recognised.
    The button cycles rabbit (single) -> mushroom cloud (Fire All) -> turtle (Fire Slow) -> rabbit."""
    got = [(chores.find(img, L, "bomb_mode_" + m, BOMB_AREA), m) for m in ("single", "all", "slow")]
    (sc, loc), mode = max(got, key=lambda g: g[0][0])
    name = "bomb_mode_" + mode
    if sc < 0.85:
        return None, None
    t = chores.tpl(name, L.s)
    return (loc[0] + t.shape[1] // 2, loc[1] + t.shape[0] // 2), mode


def fire_all_button(img, L):
    """-> centre of the "Fire All" button (shown while a bomb's mode is the mushroom cloud), or None."""
    a, aloc = chores.find(img, L, "bomb_fire_all", BOMB_AREA)
    f, _ = chores.find(img, L, "bomb_fire", BOMB_AREA)
    if a < 0.85 or a <= f:
        return None
    t = chores.tpl("bomb_fire_all", L.s)
    return aloc[0] + t.shape[1] // 2, aloc[1] + t.shape[0] // 2


def button_colour(img, L, pt):
    """'orange' | 'red' | None: the Fire button's colour around `pt`. Pressing Fire All once turns it
    orange (asking to confirm); a second press fires every bomb of the selected kind."""
    t = chores.tpl("bomb_fire", L.s)
    hw, hh = int(t.shape[1] * 0.4), int(t.shape[0] * 0.35)
    x, y = pt
    reg = img[max(0, y - hh):y + hh, max(0, x - hw):x + hw]
    if reg.size == 0:
        return None
    hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)
    strong = (hsv[..., 1] > 120) & (hsv[..., 2] > 100)
    if strong.mean() < 0.3:
        return None
    h = hsv[..., 0][strong]
    orange = float(((h >= 7) & (h <= 30)).mean())
    red = float(((h >= 165) | (h <= 4)).mean())
    if orange > 0.5:
        return "orange"
    if red > 0.5:
        return "red"
    return None


def slot_patch(img, L, key):
    """The bomb's whole slot (artwork, count and bar): it changes when its bombs are fired."""
    sc, loc = find_bomb(img, L, key)
    if sc < 0.9:
        return None
    k = L.s / chores.TPL_S
    x0, y0, x1, y1 = (int(round(v * k)) for v in RING)
    x, y = loc
    return img[max(0, y + y0):y + y1, max(0, x + x0):x + x1].astype(np.int16)


def slot_differs(a, b):
    """True if two slot_patch()es differ by more than drifting snowflakes: the count digits changed
    (a share of pixels changing strongly, not an average, since the digits are a small part)."""
    if a is None or b is None or a.shape != b.shape:
        return False
    return float((np.abs(a - b).max(axis=2) > 40).mean()) > 0.01


# ---- quick checks at a remembered spot (the rapid-fire floor bomber): ~1 ms instead of a menu-wide search
def icon_at(img, L, key, loc, pad=6):
    """Match score of a bomb's icon within a few px of its remembered top-left `loc`."""
    t = chores.tpl(BOMBS[key][1], L.s)
    if t is None or loc is None:
        return 0.0
    x, y = loc
    reg = img[max(0, y - pad):y + t.shape[0] + pad, max(0, x - pad):x + t.shape[1] + pad]
    if reg.shape[0] < t.shape[0] or reg.shape[1] < t.shape[1]:
        return 0.0
    return float(cv2.minMaxLoc(cv2.matchTemplate(reg, t, cv2.TM_CCOEFF_NORMED))[1])


def ring_selected(img, L, loc):
    """The yellow 'selected' frame around the slot whose icon's top-left is `loc`."""
    k = L.s / chores.TPL_S
    x0, y0, x1, y1 = (int(round(v * k)) for v in RING)
    x, y = loc
    ring = img[max(0, y + y0):y + y1, max(0, x + x0):x + x1]
    if ring.size == 0:
        return False
    hsv = cv2.cvtColor(ring, cv2.COLOR_BGR2HSV)
    m = (hsv[..., 0] >= 15) & (hsv[..., 0] <= 35) & (hsv[..., 1] > 120) & (hsv[..., 2] > 150)
    b = max(2, int(round(4 * k)))
    border = np.zeros(m.shape, bool)
    border[:b, :] = border[-b:, :] = True
    border[:, :b] = border[:, -b:] = True
    return float(m[border].mean()) > 0.15


def patch_at(img, L, loc):
    """slot_patch() at a remembered spot."""
    k = L.s / chores.TPL_S
    x0, y0, x1, y1 = (int(round(v * k)) for v in RING)
    x, y = loc
    return img[max(0, y + y0):y + y1, max(0, x + x0):x + x1].astype(np.int16)


def fire_at(img, L, pt):
    """Score of the plain Fire button picture centred on a remembered point `pt`."""
    t = chores.tpl("bomb_fire", L.s)
    if t is None or pt is None:
        return 0.0
    x, y = pt[0] - t.shape[1] // 2, pt[1] - t.shape[0] // 2
    pad = 6
    reg = img[max(0, y - pad):y + t.shape[0] + pad, max(0, x - pad):x + t.shape[1] + pad]
    if reg.shape[0] < t.shape[0] or reg.shape[1] < t.shape[1]:
        return 0.0
    return float(cv2.minMaxLoc(cv2.matchTemplate(reg, t, cv2.TM_CCOEFF_NORMED))[1])
