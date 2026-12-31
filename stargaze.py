"""The Stargazing menu: what every star and upgrade costs, and reading its cards (level, price, how much you have).

Prices: the wiki's tables (shminer.miraheze.org/wiki/Stargazing, read Dec 28, 2026). They're used for the levels after the
next one; the next one's price is always the game's own, read from the card. The two may differ by a few (the game rounds
its own way): NEAR. Further apart = the game has changed its prices, and nothing is bought.
"""
import os
import numpy as np
import cv2
import readers

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = os.path.join(HERE, "readers_cards.npz")          # what each card's name looks like (made by tools_cards.py)
NEAR = 0.002                                             # share a price may differ from the table

# star: (cost of level 2, times this per level, last level these hold for)
STARS = {"Aries": (150, 1.25, 28), "Taurus": (150, 1.25, 22), "Gemini": (150, 1.25, 28), "Cancer": (300, 1.25, 48),
         "Leo": (10000, 3, 5), "Virgo": (300, 1.25, 30), "Libra": (300, 1.25, 22), "Scorpio": (150, 1.15, 52),
         "Sagittarius": (500, 1.25, 17), "Capricorn": (300, 1.25, 23), "Aquarius": (3000, 1.4, 25)}
SS = "Super Stars"
_V = {"M": "Magma Veins", "V": "Virtual Veins", "S": "Space Veins", "C": "Cloud Veins", "A": "Atomic Veins",
      "D": "Deepsea Veins", "B": "Beach Veins", "Y": "Valley Veins", "T": "Stone Veins"}
# upgrade: (cost of level 1, times this per level, what each level from 1 on is paid with, {level: its own price})
# (up to the first level that needs something the Resources window doesn't have yet)
UPGRADES = {
    "Upgrade Telescope": (1, 1.25, ["T", "M", "V", "S", SS, "A", "C", "B", SS, "Y", "C", SS, "Y"],
                          {1: 1, 2: 1, 3: 5469, 4: 6836, 5: 10, 6: 10680, 7: 13350, 8: 16687, 9: 100, 10: 26080, 11: 32600, 12: 500, 13: 50930}),
    "Auto-catch Stars": (5500, 1.25, ["V", "C", "D", "M", SS, "A", "B", "M", "Y", SS, "C", "S", "M", "A", SS], {5: 10, 10: 25, 15: 50}),
    "Star Spawn Rate": (6500, 1.25, ["M", "S", "C", "V", SS, "D", "C", "Y", "S", SS, "D", "B", "C", "Y", SS, "S", "A", "V", "M", "D"],
                        {5: 10, 10: 25, 15: 50}),
    "Double Star Chance": (7500, 1.25, ["S", "M", "C", "V", SS, "A", "D", "S", "A", SS, "B", "D", "C", "V", SS, "S", "M", "D", "B", "Y"],
                           {5: 10, 10: 25, 15: 50}),
    "Super Star Spawn Rate": (9500, 1.25, ["C", "V", "A", "M", SS, "C", "B", "C", "S", SS, "V", "C", "B", "A", SS, "C", "Y", "S", "M", "B"],
                              {5: 10, 10: 25, 15: 50}),
    "Star Supernova Chance": (50000, 1.3, ["A", "B", "S", "Y", SS, "M", "C", "V", "D", SS, "B", "Y", "A", "V", SS, "C", "B", "D", "Y", "C"],
                              {5: 50, 10: 125, 15: 250})}
TAB = {**dict.fromkeys(STARS, "stars"), **dict.fromkeys(UPGRADES, "upgrades")}


def pay(name, level):
    """What reaching `level` is paid with ("Scorpio", "Cloud Veins", "Super Stars"), or None if that isn't known."""
    if name in STARS:
        return name if 2 <= level <= STARS[name][2] else None
    kinds = UPGRADES[name][2]
    return _V.get(kinds[level - 1], SS) if 1 <= level <= len(kinds) else None


def price(name, level):
    """The table's price for going from the level before to `level`, or None."""
    if not pay(name, level):
        return None
    if name in STARS:
        first, times, _ = STARS[name]
        return int(first * times ** (level - 2) + .5)
    first, times, _, own = UPGRADES[name]
    return own.get(level) or int(first * times ** (level - 1))


def last(name, most=None):
    """The highest level the table knows a price for, and that the game allows (most, from the card)."""
    top = STARS[name][2] if name in STARS else len(UPGRADES[name][2])
    return min(top, most or top)


def agrees(name, level, seen):
    """Is the card's price for `level` the one the table has, give or take the rounding?"""
    p = price(name, level)
    return bool(p and seen) and abs(p - seen) <= max(1, NEAR * p)


def cost(name, now, to, seen=None):
    """What the levels now + 1 .. to cost -> {"Cloud Veins": 110595, ...}. `seen`: the card's own price for the next one."""
    out = {}
    for lv in range(now + 1, to + 1):
        k = pay(name, lv)
        if not k:
            return None
        out[k] = out.get(k, 0) + (seen if seen and lv == now + 1 else price(name, lv))
    return out


# ---------------------------------------------------------------- the cards
def S(x, y):                                             # a spot on the 55 % pictures -> reference px
    return 164 + (x / .55 - 368) / 2.0308, 63 + (y / .55 - 45) / 2.0308


def _d(v):
    return v / .55 / 2.0308


VIEW = {"stars": (S(0, 300)[1], S(0, 988)[1]), "upgrades": (S(0, 180)[1], S(0, 988)[1])}     # a card must lie in here whole
AREA = (*S(1185, 178), *S(1700, 990))                    # everything that's looked at
EDGE = S(1561, 0)[0]                                     # inside every price button's left edge, where nothing is written
BUTTON = {"stars": 50.0, "upgrades": 77.0}               # how tall those buttons are
# what's where, from the button's top: (x0, x1, middle, half its height)
PARTS = {"stars": {"name": (*(S(x, 0)[0] for x in (1360, 1516)), -_d(170), _d(11)),
                   "level": (*(S(x, 0)[0] for x in (1546, 1664)), -_d(170), _d(11)),
                   "have": (*(S(x, 0)[0] for x in (1580, 1656)), -_d(23.5), _d(11)),
                   "price": (*(S(x, 0)[0] for x in (1558, 1650)), _d(40), _d(11))},
         "upgrades": {"name": (*(S(x, 0)[0] for x in (1232, 1526)), -_d(46), _d(12)),
                      "level": (*(S(x, 0)[0] for x in (1553, 1655)), -_d(86), _d(10.5)),
                      "have": (*(S(x, 0)[0] for x in (1558, 1650)), _d(53), _d(10.5)),
                      "price": (*(S(x, 0)[0] for x in (1558, 1650)), _d(74.5), _d(10.5))}}
SPOT = {"stars": _d(31), "upgrades": _d(46)}             # where to tap, from the button's top
MIDDLE = S(1604, 0)[0]
# where a button works, for the spot that's tapped. Close to the bar at the bottom the game ignores taps, though the button is in
# view whole (Dec 30: Libra's, tapped 24 above the bar). So it must be further in; where exactly that ends isn't known.
REACH = {t: (y0 + 40, y1 - 150) for t, (y0, y1) in VIEW.items()}
WHEEL_AT, NOTCH = S(1430, 560), 63.46                    # where the mouse wheel is turned, and how far one notch moves the page
LEFT = 848.0                                             # the menu's left edge: the mine is beside it
PITCH = {"stars": 258.0, "upgrades": 201.1}              # from one card to the next
_names = [None]


def names():
    """{name: [what it looks like, ...]}: "Gemini" is from the 4K pictures, "Gemini@1540" from a window that's 1540 px high."""
    if _names[0] is None:
        out = {}
        with np.load(NAMES) as z:
            for k in z.files:
                out.setdefault(k.partition("@")[0], []).append(z[k].astype(np.int16))
        _names[0] = out
    return _names[0]


def cells(img, L, box, channel=None):
    """The characters in a box. Not white (a name is yellow, a dark button's text grey): that colour channel, brightened."""
    if channel is None:
        return readers.cells(img, L, box)
    x0, y0, x1, y1 = L.box(box)
    x0, y0 = max(0, x0), max(0, y0)
    g = img[y0:y1, x0:x1][..., channel].astype(np.float32)
    top = np.percentile(g, 99.5) if g.size else 0
    if top < 60:
        return []
    big = np.zeros((y1, x1, 3), np.uint8)
    big[y0:y1, x0:x1] = np.clip(g * (245 / top), 0, 255)[..., None]
    return readers.cells(big, L, box)


def text(cs):
    """Characters -> a string, or None if there are none or one of them is unclear."""
    s = ""
    for c in cs:
        ch, sure = readers.character(c)
        if sure < readers.CLEAR:
            return None
        s += ch
    return s or None


def tops(img, L, tab, asking=False):
    """The top (reference px) of each price button that's in view whole, and whether it's lit -> [(y, lit), ...]
    asking: the orange ones instead, that wait for a second tap (only on the Upgrades tab)."""
    x = L.pt(EDGE, 0)[0]
    y0, y1 = L.pt(0, AREA[1])[1], L.pt(0, AREA[3])[1]
    if x + 2 >= img.shape[1] or y1 > img.shape[0]:
        return []
    c = img[y0:y1, x:x + 3].astype(np.int16).mean(1)
    red = (c[:, 2] > 55) & (c[:, 1] < 60) & (c[:, 0] < 70) & (c[:, 2] > 2.2 * np.maximum(c[:, 1], c[:, 0]))
    if asking:
        red = (c[:, 2] > 190) & (c[:, 1] > 75) & (c[:, 1] < 160) & (c[:, 0] < 90)
    e = np.flatnonzero(np.diff(np.concatenate([[0], red.astype(np.int8), [0]])))
    out = []
    for a, b in zip(e[::2], e[1::2]):
        if abs((b - a) / L.s - BUTTON[tab]) < 5:
            out.append((AREA[1] + a / L.s, bool(np.median(c[a:b, 2]) > 135)))
    return out


def which(cs):
    """The card's name from its characters, or None if it isn't clearly one."""
    if not cs:
        return None
    a = np.array(cs, np.int16)
    e = sorted((min(float(np.abs(a - n).mean()) / 255 for n in looks), k) for k, looks in names().items() if looks[0].shape == a.shape)
    return e[0][1] if e and e[0][0] < .12 and (len(e) < 2 or e[1][0] > 1.5 * e[0][0]) else None


def cards(img, L, tab, asking=False):
    """The cards in view whole -> [{name, level, most, have, price, lit, y}, ...]. What's unclear is None. (asking: see tops)"""
    out = []
    for y, lit in tops(img, L, tab, asking):
        part = {k: (x0, y + m - h, x1, y + m + h) for k, (x0, x1, m, h) in PARTS[tab].items()}
        if part["level"][1] < VIEW[tab][0]:
            continue                                     # partly behind the bar at the top
        grey = None if lit else 1
        a, _, b = (text(cells(img, L, part["level"])[3:]) or "").partition("/")          # (without "Lvl")
        ok = a.isdigit() and b.isdigit() and int(a) <= int(b)
        out.append({"name": which(cells(img, L, part["name"], 2)), "level": int(a) if ok else None, "most": int(b) if ok else None,
                    "have": readers.number((text(cells(img, L, part["have"], None if tab == "stars" else grey)) or "").rstrip("/")),
                    "price": readers.number(text(cells(img, L, part["price"], grey))), "lit": lit, "y": round(float(y), 1)})
    return out
