"""Reads the game's numbers: level, gold, the Resources lists, the floor list and Contracts.

The game draws all of them in one font at one size, always in the same places, so nothing is searched
for: each field has a fixed box, and each character is boiled down to 8 x 12 grey values and compared
with the few patterns in readers_glyphs.npz (made by tools_glyphs.py). A character that isn't clearly
one pattern makes the whole field unreadable (None): a number is right or it's unknown, never a guess.
"""
import os, re
import numpy as np
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
ATLAS = os.path.join(HERE, "readers_glyphs.npz")
PITCH, TALL = 9.3, 11.8          # reference px between characters, height of a digit
W, H = 8, 12
CLOSE, CLEAR = 0.13, 1.35         # worst match that still counts; how much worse the runner-up must be, looking
                                  # only where the two differ (8 and 0 differ in their middle alone)
UNITS = {"": 1, "k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12, "q": 1e15}


def S(x, y):                      # a spot on the 42 % pictures -> reference px
    return 164 + (x / .42 - 369) / 2.042, 63 + (y / .42 - 45) / 2.042


def _box(x0, y0, x1, y1):
    return (*S(x0, y0), *S(x1, y1))


ROW0, ROW_H = 173.1, 18.14        # Resources: middle of the first row, distance between rows
FIELDS = {"level": _box(160, 80, 184, 97), "gold": _box(533, 51, 606, 66),
          "points": _box(1220, 110, 1286, 127), "contract": _box(1126, 110, 1161, 127),
          "contract_floor": _box(953, 236, 973, 252), "progress": _box(1022, 236, 1188, 254)}
ORES = {1: ["Tin", "Copper", "Mithril", "Adamant", "Runite", "Citrine", "Amethyst", "Topaz", "Obsidian", "Demonite",
            "VR-Tin", "VR-Amethyst", "VR-Demonite", "VR-ERROR", "Lunarium", "Earth-C-137", "Meteorite", "Singularity",
            "Halium", "Blasphemite", "Angelite", "Elysium", "Enemite", "Beepboopium", "Radion-73", "Cranium"],
        2: ["Lapis", "Quartz", "Glacialite", "Twinklestone", "Sandcasium", "Clamite", "Thunderstone", "Crabrock",
            "Hailstone", "Frostbite", "Icebloom", "Pinguinus", "Macawrock", "Cocore"]}
STARS = ["Super Stars", "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius",
         "Capricorn", "Aquarius"]          # in the order of the Resources window
VEINS = ["Item Chests", "Relic Chests", "Mythic Chests", "Divine Chests", "Drone Points", "Skill Points", "Stone Veins",
         "Magma Veins", "Virtual Veins", "Space Veins", "Cloud Veins", "Atomic Veins", "Deepsea Veins", "Beach Veins", "Valley Veins"]


def row_box(row, col):
    """The value on row `row` (0 = first) of the Resources window; col 'ore', 'bar' or 'bag'."""
    y = ROW0 + ROW_H * row
    x0, x1 = {"ore": (386, 445), "bar": (486, 545), "bag": (426, 490)}[col]
    return _box(x0, y - 8.2, x1, y + 8.2)


_atlas, _where = [None], {}       # _where: character -> its patterns


def atlas():
    if _atlas[0] is None:
        with np.load(ATLAS) as z:
            chars = z["chars"]
            _atlas[0] = (chars, z["cells"].astype(np.int16).reshape(len(chars), -1))
            _where.update({str(k): np.flatnonzero(chars == k) for k in set(chars)})
    return _atlas[0]


def cells(img, L, box, after_word=False):
    """The characters in a field, left to right, each as H x W grey values (0-255).
    after_word: what's cut off by the box's left edge, with a space after it, is a word's end and left out."""
    x0, y0, x1, y1 = L.box(box)
    r = img[max(0, y0):y1, max(0, x0):x1]
    if r.size == 0:
        return []
    v = r.min(-1).astype(np.float32)                   # white text: every channel is high
    # What's behind the text, row by row: brightness that is wider than a character. (Contracts' numbers lie
    # on a bar that turns green as it fills, so there isn't one background colour - Dec 23.)
    wide = np.ones((1, int(round(PITCH * L.s)) | 1), np.uint8)
    lo = np.minimum(cv2.morphologyEx(v, cv2.MORPH_OPEN, wide, borderType=cv2.BORDER_REPLICATE), 150)
    v = np.clip((v - lo - 12) / (238 - lo), 0, 1)
    on = v > 0.42
    cols = on.any(0)
    edge = np.flatnonzero(np.diff(np.concatenate([[0], cols.astype(np.int8), [0]])))
    pitch, tall = PITCH * L.s, int(round(TALL * L.s))
    runs = []
    for a, b in zip(edge[::2], edge[1::2]):
        if runs and b - runs[-1][0] <= 0.92 * pitch:   # a faint stroke broke one character in two
            runs[-1][1] = b
        else:
            runs.append([a, b])
    if after_word and len(runs) > 1 and runs[0][0] == 0 and runs[1][0] - runs[0][1] > 0.9 * pitch:
        del runs[0]
    spans = []
    for a, b in runs:
        k = max(1, int(round((b - a) / pitch)))        # touching characters: cut evenly
        spans += [(a + (b - a) * i / k, a + (b - a) * (i + 1) / k) for i in range(k)]
    boxes = []
    for a, b in spans:
        ys = np.flatnonzero(on[:, int(a):max(int(a) + 1, int(np.ceil(b)))].any(1))
        boxes.append((a, b, ys[0], ys[-1] + 1))
    if not boxes:
        return []
    base = int(np.median([q[3] for q in boxes]))       # the line's bottom ('/' reaches below it)
    top, hw = base - tall, pitch / 2
    pad = cv2.copyMakeBorder(v, 12, 12, 12, 12, cv2.BORDER_CONSTANT)
    out = []
    for a, b, _, _ in boxes:
        c = (a + b) / 2
        g = pad[max(0, top - 1 + 12):base + 1 + 12, max(0, int(round(c - hw)) + 12):int(round(c + hw)) + 12]
        if g.shape[0] < 4 or g.shape[1] < 4:
            return []
        out.append((cv2.resize(g, (W, H), interpolation=cv2.INTER_AREA) * 255).astype(np.uint8))
    return out


_known = {}                      # cells seen before: the same pixels are the same character


def character(c):
    """-> (the character this cell shows, how sure: CLEAR or more counts). 0 = like nothing known."""
    k = c.tobytes()
    if k not in _known:
        if len(_known) > 5000:
            _known.clear()
        _known[k] = _character(c)
    return _known[k]


def _character(c):
    chars, A = atlas()
    D = np.abs(A - c.reshape(-1).astype(np.int16))
    e = D.mean(1) / 255
    i = int(np.argmin(e))
    if e[i] > CLOSE:
        return str(chars[i]), 0.0
    sure = 9.0
    for k, same in _where.items():
        if k == chars[i]:
            continue
        j = same[np.argmin(e[same])]
        if e[j] < 1.1 * e[i]:
            return str(chars[i]), 0.0
        if e[j] < 2.2 * e[i] + 0.02:                       # close enough to be mistaken for it
            differ = np.abs(A[i] - A[j]) > 70
            sure = min(sure, D[j][differ].mean() / max(D[i][differ].mean(), 4.0) if differ.sum() > 1 else 0.0)
    return str(chars[i]), sure


def text(img, L, box, after_word=False):
    """The field's characters as a string, or None if any of them is unclear."""
    s = ""
    for c in cells(img, L, box, after_word):
        ch, sure = character(c)
        if sure < CLEAR:
            return None
        s += ch
    return s or None


def number(s):
    """'17.44m' -> 17440000.0; None for anything that isn't a plain number."""
    m = re.fullmatch(r"(\d{1,3}(?:\.\d{1,3})?)([kmbtq])|(\d+)", s or "")
    if not m:
        return None
    return int(m[3]) if m[3] else round(float(m[1]) * UNITS[m[2]])


PLAYED = {"cloud": (1111, 400.5, 1300, 418), "local": (1111, 601.4, 1300, 618.8)}     # the Cloud menu's two saves


def played(img, L, which):
    """How long a save has been played, in seconds: '25d 19h 05m 50s'. None if any digit is unclear. The unit letters are
    only counted, not read: the patterns don't have all of them, and their places are fixed."""
    c = cells(img, L, PLAYED[which])
    if not 12 <= len(c) <= 14:
        return None
    n = len(c)
    d = ""
    for i, x in enumerate(c):
        if n - i in (1, 4, 7, 10):
            continue
        ch, sure = character(x)
        if sure < CLEAR or not ch.isdigit():
            return None
        d += ch
    days, h, m, s = int(d[:-6]), int(d[-6:-4]), int(d[-4:-2]), int(d[-2:])
    return None if h > 23 or m > 59 or s > 59 else ((days * 24 + h) * 60 + m) * 60 + s


def field(img, L, name):
    """(Contracts 1 to 9: the end of the word "Contract" reaches into the number's box. The space after it tells.)"""
    return number(text(img, L, FIELDS[name], name == "contract"))


def progress(img, L):
    """Contracts' progress bar -> (bars owned, bars needed) or None."""
    a = (text(img, L, FIELDS["progress"]) or "").split("/")
    v = [number(x) for x in a]
    return tuple(v) if len(v) == 2 and None not in v else None


def contract_full(img, L):
    """Is Contracts' progress bar full? Judged by the colour of its right end, clear of the numbers. None = no bar there."""
    x0, y0, x1, y1 = L.box(_box(1207, 242, 1209, 249))
    p = img[y0:y1, x0:x1]
    if p.size == 0:
        return None
    c = np.median(p.reshape(-1, 3), 0)
    return True if np.abs(c - (49, 138, 33)).max() <= 30 else False if np.abs(c - (66, 52, 49)).max() <= 25 else None


BANNER = (462, 329, 552, 348)


def floor_banner(img, L):
    """The floor number in the sign ("Stone, Floor 5") that shows for ~1.4 s when the mine has moved to another floor,
    or None. The letters of "Floor" aren't in the atlas, but always look like the same digits: that's the check."""
    got = [character(c) for c in cells(img, L, BANNER)]
    if not 6 <= len(got) <= 7 or "".join(c for c, _ in got[1:5]) != "1bbt" or min(s for _, s in got[5:]) < CLEAR:
        return None
    return number("".join(c for c, _ in got[5:]))


def resource(img, L, tab, name, kind="ore"):
    """One line of the open Resources tab ('w1', 'w2', 'star', 'bag') -> number or None."""
    if tab == "star":
        return number(text(img, L, row_box(STARS.index(name), "ore")))
    if tab == "bag":
        return number(text(img, L, row_box(VEINS.index(name), "bag")))
    return number(text(img, L, row_box(ORES[int(tab[1])].index(name), kind)))


def row_names(tab):
    return STARS if tab == "star" else VEINS if tab == "bag" else ORES[int(tab[1])]


def row_kinds(tab):
    return ("ore",) if tab == "star" else ("bag",) if tab == "bag" else ("ore", "bar")


def rows(img, L, tab):
    """Everything on the open Resources tab, as the game writes it: {name: ["17.44m", ...]} (ores: ore and bar).
    None = there's something, but it's unclear. Rows the game leaves empty (not discovered yet) are left out."""
    out = {}
    for i, name in enumerate(row_names(tab)):
        got = []
        for kind in row_kinds(tab):
            box = row_box(i, kind)
            s = text(img, L, box)
            if s is None:
                x0, y0, x1, y1 = L.box(box)
                p = img[y0 + 2:y1 - 2, x0:x1]
                if p.size and int(p.max()) < 100:            # nothing written there at all
                    continue
            got.append(s if number(s) is not None else None)
        if got:
            out[name] = got
    return out


# ---------------------------------------------------------------- the floor list
FLOOR_TOP, FLOOR_H = 147.4, 28.13          # 42 % picture: middle of the first row, distance between rows
FIRST = {1: 1, 2: 43}                      # the first floor on each world's page
LAST = {1: 42, 2: 62}


def world_of(floor):
    return 1 if floor <= LAST[1] else 2


def floor_spot(floor):
    """Middle of a floor's button in the floor list, reference px (its world's page must be showing)."""
    i = floor - FIRST[world_of(floor)]
    return S(391 if i % 2 == 0 else 581, FLOOR_TOP + FLOOR_H * (i // 2))


def _is(img, L, spot, dx, dy, want):
    """Is the flat colour (dx, dy) reference px from `spot` like `want` (B, G, R)?"""
    x, y = L.pt(spot[0] + dx, spot[1] + dy)
    p = img[y - 1:y + 2, x - 1:x + 2].reshape(-1, 3).astype(int)
    return bool(len(p)) and int(np.abs(np.median(p, 0) - want).max()) <= 40


RED, GREEN = (41, 28, 165), (66, 178, 16)      # the game's button colours
DIM = (8, 8, 41)                               # a dark button
FLOOR_AUTO = (826.7, 645.0)                    # the mine's Auto button, under the floor arrows


def floor_auto(img, L):
    """That button: 'on' (green), 'off' (dark, though it can always be tapped: Dec 28) or None. Going to a floor from the
    floor list switches it off."""
    return next((n for n, c in (("on", GREEN), ("off", DIM), ("off", RED)) if _is(img, L, FLOOR_AUTO, 0, -7.2, c)), None)


def floor_state(img, L, floor):
    """'here' (green), 'other' (red) or None (not a floor button: locked, or not the floor list)."""
    s = floor_spot(floor)
    return "here" if _is(img, L, s, -22, 0, GREEN) else "other" if _is(img, L, s, -22, 0, RED) else None


def current_floor(img, L, world):
    """The floor the mine is on, if it's on the page showing; else None."""
    f = [n for n in range(FIRST[world], LAST[world] + 1) if floor_state(img, L, n) == "here"]
    return f[0] if len(f) == 1 else None


def floor_on_page(img, L, world):
    """Like current_floor, but 0 when the page clearly shows floors and the mine is on none of them.
    (World 2's page may have only a few floors open after a prestige, or none.)"""
    st = [floor_state(img, L, n) for n in range(FIRST[world], LAST[world] + 1)]
    n = st.count("here")
    return (FIRST[world] + st.index("here") if n == 1 else
            0 if n == 0 and (st.count("other") >= 5 or world == 2 and last_floor(img, L, 2) is not None) else None)


def last_floor(img, L, world):
    """The deepest floor on the page showing: the game lists the unlocked ones only, without gaps.
    0: world 2's page is open, but empty. None = unclear."""
    st = [floor_state(img, L, n) for n in range(FIRST[world], LAST[world] + 1)]
    n = st.index(None) if None in st else len(st)
    if not n:
        return 0 if world == 2 and not any(st) and world_2_empty(img, L) else None
    return FIRST[world] + n - 1 if not any(st[n:]) else None


PANEL, NOTICE = (81, 79, 104), (23, 18, 8)      # the floor list's plain background; the dark box behind a line of text


def world_2_empty(img, L):
    """World 2's page after a prestige (Dec 28): its button works, but the page only says "Clear Floor 42 To Proceed".
    True = that box is there (over the places of floors 45 and 46) and there's bare background where the others would be."""
    return (all(_is(img, L, (x, 231.9), 0, 0, NOTICE) for x in (361.5, 369.7, 647.5, 654.3))
            and all(_is(img, L, floor_spot(f), -22, 0, PANEL) for f in range(FIRST[2], LAST[2] + 1) if f not in (45, 46)))


WORLD_2 = (639.7, 178.5)


def world_2_locked(img, L):
    """Is the floor list's button for world 2 dark?"""
    return _is(img, L, WORLD_2, -10, 0, DIM) and _is(img, L, WORLD_2, 9, 0, DIM)


STAR_TILES = os.path.join(HERE, "readers_stars.npz")     # each star's symbol, 10 x 10 (tools_glyphs.py)


def star_tile(img, L, floor):
    """The little square beside a floor's button, 10 x 10 colours; a star's symbol if one is there."""
    odd = (floor - FIRST[world_of(floor)]) % 2 == 0
    y = FLOOR_TOP + FLOOR_H * ((floor - FIRST[world_of(floor)]) // 2)
    x = 336 if odd else 637.5
    x0, y0, x1, y1 = L.box(_box(x - 14, y - 11, x + 14, y + 11))
    return cv2.resize(img[y0:y1, x0:x1], (10, 10), interpolation=cv2.INTER_AREA)


_stars = [None, None]
# The five floors each star moves between (from its card in the Stargazing menu, Dec 28)
STAR_AT = {"Aries": (8, 12, 19, 22, 26), "Taurus": (3, 6, 9, 27, 36), "Gemini": (9, 18, 29, 40, 60), "Cancer": (4, 28, 39, 41, 47),
           "Leo": (5, 13, 26, 43, 58), "Virgo": (12, 17, 23, 41, 58), "Libra": (4, 13, 17, 39, 42), "Scorpio": (21, 27, 36, 44, 59),
           "Sagittarius": (7, 17, 21, 46, 59), "Capricorn": (2, 5, 30, 54, 57), "Aquarius": (12, 17, 29, 34, 51)}


def star_covered(img, L, world):
    """The floors whose star square is hidden under the game's "please update" notice."""
    if _stars[1] is None:
        with np.load(STAR_TILES) as z:
            _stars[1] = {int(k[1:]): z[k].astype(np.int16) for k in z.files if k[0] == "_"}
    return [f for f, t in _stars[1].items() if world_of(f) == world and np.abs(t - star_tile(img, L, f)).mean() < 15]


def star_deduced(name, covered, last):
    """Where a star must be that's nowhere to be seen -> the one covered floor of its five; 0 = it can also be on a locked floor
    (or on two covered ones); None = all its floors are there to see, so it was overlooked."""
    hid, locked = [f for f in STAR_AT[name] if f in covered], not last or max(STAR_AT[name]) > last
    return 0 if locked or len(hid) > 1 else hid[0] if hid else None


def star_floors(img, L, world):
    """{star name: the floor it's on right now}, for the world page showing."""
    if _stars[0] is None:
        with np.load(STAR_TILES) as z:
            ks = [k for k in z.files if k[0] != "_"]
            _stars[0] = (ks, np.array([z[k] for k in ks], np.int16))
    names, T = _stars[0]
    out = {}
    for f in range(FIRST[world], LAST[world] + 1):
        e = np.abs(T - star_tile(img, L, f).astype(np.int16)).mean((1, 2, 3))
        a, b = np.sort(e)[:2]
        if a < 40 and b > 1.7 * a:             # clearly this star's symbol: 2.0 or more, an empty square 1.4 at most (Dec 28)
            out[names[int(e.argmin())]] = f
    return out


# ---------------------------------------------------------------- which floors have what
ZONES = [("Stone Veins", 1, 5), ("Magma Veins", 9, 6), ("Virtual Veins", 19, 4), ("Space Veins", 25, 4), ("Cloud Veins", 31, 4),
         ("Atomic Veins", 37, 4), ("Deepsea Veins", 43, 4), ("Beach Veins", 49, 4), ("Valley Veins", 55, 4), ("", 61, 2)]


def _floors():
    """{ore or vein: its floors}. Each pair of floors in a zone has two ores: the zone's 1st + 2nd, 2nd + 3rd, ...
    (The Magma zone begins with the Stone zone's last ore.)"""
    names, out, i = ORES[1] + ORES[2], {}, 0
    for vein, first, n in ZONES:
        if vein == "Magma Veins":
            i -= 1
        ores = names[i:i + n]
        i += n
        for row in range(n - 1):
            for f in (first + 2 * row, first + 2 * row + 1):
                for o in ores[row:row + 2]:
                    out.setdefault(o, []).append(f)
                if vein:
                    out.setdefault(vein, []).append(f)
    return out


FLOORS = _floors()


# ---------------------------------------------------------------- bombs
BOMB_FILE = os.path.join(HERE, "readers_bombs.npz")
BOMB_NAMES = {"gem": "Gem Bomb", "cherry": "Cherry Bomb", "battery": "Battery Bomb", "d20": "D20 Bomb",
              "veinmorpher": "Veinmorpher", "basic": "Basic Bomb", "chain": "Chain Bomb", "plenty": "Bomb Of Plenty",
              "exp": "Exp Bomb", "mega": "MEGABOMB", "purple": "Infinity Bomb", "transmuter": "Transmuter Bomb"}
BOMB_SLOTS = {k: S(281.8 + 49.04 * (i if i < 5 else i - 5), 637.4 if i < 5 else 691.8) for i, k in enumerate(BOMB_NAMES)}
BOMB_SHOWN = S(280.6, 749.7)          # the selected bomb's picture, beside its name
BOMB_AUTO = S(270, 569.5)             # the bomb in the autobomb's box
BOMB_SWITCH, CHERRY_SWITCH = S(270, 603), S(306, 605)      # Auto / Stop, and the cherry button beside it
AUTO_COMPLETE = S(939, 172)                                # Contracts' tick box
_bombs = [None]


def bomb_scores(img, L, at, slack=2):
    """{bomb: share of its fingerprint that matches at the spot `at`}."""
    if _bombs[0] is None:
        with np.load(BOMB_FILE) as z:
            _bombs[0] = {k: (z[k + "_at"], z[k + "_col"]) for k in BOMB_NAMES}
    x, y = L.pt(*at)
    out = {}
    for k, (p, col) in _bombs[0].items():
        q = np.round(p * L.s).astype(int) + (x, y)
        if q.min() < slack or (q.max(0) + slack >= (img.shape[1], img.shape[0])).any():
            return {n: 0.0 for n in BOMB_NAMES}
        out[k] = max(float((np.abs(img[q[:, 1] + dy, q[:, 0] + dx].astype(np.int16) - col).max(1) <= 40).mean())
                     for dy in range(-slack, slack + 1) for dx in range(-slack, slack + 1))
    return out


def bomb_in_slot(img, L, bomb):
    """Is `bomb` in its place in the bomb grid? Numbers cover part of the drawing, so this is a looser look;
    after the tap, the selected bomb's own uncovered picture is what counts."""
    s = bomb_scores(img, L, BOMB_SLOTS[bomb])
    return s[bomb] >= 0.55 and s[bomb] >= max(v for k, v in s.items() if k != bomb) + 0.02


def bomb_at(img, L, at, need=0.6):
    """Which bomb is drawn at a spot, or None if that isn't clear."""
    s = sorted(bomb_scores(img, L, at).items(), key=lambda t: -t[1])
    return s[0][0] if s[0][1] >= need and s[0][1] - s[1][1] >= 0.2 else None


# ---------------------------------------------------------------- switches
FACE_GREENS = (GREEN, (66, 181, 24))
AUTO_FACE, CHERRY_FACE = _box(255, 595, 285, 609), _box(296, 597, 316, 612)


def _face(img, L, box):
    """'green', 'red' or None: a button's colour, by how much of its face has the game's green or red
    (its words and symbols cover the rest). Works at any window size."""
    x0, y0, x1, y1 = L.box(box)
    p = img[max(0, y0):y1, max(0, x0):x1].astype(np.int16)
    if p.size == 0:
        return None
    g = np.logical_or.reduce([np.abs(p - c).max(-1) <= 40 for c in FACE_GREENS]).mean()
    r = (np.abs(p - RED).max(-1) <= 40).mean()
    return "green" if g > 0.09 and r < 0.05 else "red" if r > 0.2 and g < 0.08 else None


def autobomb_on(img, L):
    """True (green, "Stop"), False (red, "Auto") or None (covered, or the bomb menu is closed)."""
    return {"green": True, "red": False}.get(_face(img, L, AUTO_FACE))


def cherry_saved(img, L):
    """The small button beside it: True (green, pause sign: Cherry Bomb charges are kept) or False (red)."""
    return {"green": True, "red": False}.get(_face(img, L, CHERRY_FACE))


DRONE_FILE = os.path.join(HERE, "readers_drones.npz")
DRONE_BTN, DRONE_LABEL = (516, 733, 552, 754), _box(339, 602, 445, 615)
DRONE_SPOT = (534, 743.5)
DRONES = ["off", "golden", "rainbow", "g_rainbow"]          # the order the button steps through
_drones = [None]


# Two more switches of the mine: green with a pause sign = paused, red = going. {name: (where to tap, its face)}
PAUSES = {"drones": ((655, 743.5), (638, 733, 672, 754)), "chain bombs": ((556, 908), (537, 899, 575, 918))}


def paused(img, L, what):
    """Are the drones / the chain bombs paused altogether? True, False or None (covered)."""
    return {"green": True, "red": False}.get(_face(img, L, PAUSES[what][1]))


def drone_label(img, L):
    x0, y0, x1, y1 = L.box(DRONE_LABEL)
    return cv2.resize(img[y0:y1, x0:x1].min(-1), (64, 10), interpolation=cv2.INTER_AREA)


def drone_mode(img, L):
    """What the drones pause on: 'off' (red button), 'golden', 'rainbow' or 'g_rainbow' (green, with a label
    saying which), or None if that isn't clear."""
    face = _face(img, L, DRONE_BTN)
    if face == "red":
        return "off"
    if face != "green":
        return None
    if _drones[0] is None:
        with np.load(DRONE_FILE) as z:
            _drones[0] = {k: z[k].astype(np.int16) for k in z.files}
    p = drone_label(img, L).astype(np.int16)
    e = sorted((float(np.abs(p - t).mean()), k) for k, t in _drones[0].items())
    return e[0][1] if e[0][0] < 25 and e[1][0] > 1.6 * e[0][0] else None


def auto_complete(img, L):
    """Contracts' Auto Complete box: True (ticked), False (empty) or None (not showing)."""
    x0, y0, x1, y1 = L.box(_box(925, 160, 953, 186))
    f = img[y0:y1, x0:x1].astype(np.int16)
    if f.size == 0:
        return None
    gold = np.logical_or.reduce([np.abs(f - c).max(-1) <= 40 for c in ((33, 154, 239), (66, 211, 255), (16, 93, 206))]).mean()
    if gold < 0.15:                                        # no golden frame here: not the box
        return None
    x0, y0, x1, y1 = L.box(_box(933, 166, 945, 179))
    f = img[y0:y1, x0:x1].astype(np.int16)
    white, dark = (f.min(-1) > 190).mean(), (np.abs(f - (74, 56, 41)).max(-1) <= 25).mean()
    if dark < 0.15:                                        # nor its dark inside
        return None
    return True if white > 0.15 else False if white < 0.03 else None
