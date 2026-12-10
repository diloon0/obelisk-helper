"""Reads the event's Refinery tab: every refinery upgrade's name, level / max and effect text.

A record only (data/refinery.csv): nothing here feeds stats, the planner or any setting.

The upgrade rows use the same layout as the Snowflakes tab: a dark name box, then a "level/max"
box with the effect box under it, then the cost button (never tapped). Levels are read with
the helper's own digit reader (snowtab.read_boxes); names, section headings and effects are
read with Windows' built-in OCR. The list is longer than the screen, so it is read in
overlapping screenfuls. Each screenful is placed in the known list (KNOWN, in the game's order) by
what it shows: headings, names, maxes and locked rows. Every row is seen on ~3 screens and the
majority read wins. The scrollbar tells a lost drag from the end of the list.
"""
import asyncio, difflib, re
import numpy as np
import cv2
import snowtab

REFINERY_TAB = (1163, 950)              # bottom tab bar, reference layout (between Fight and Training)
NAME_X = (1000, 1330)                   # section headings, name boxes and the "Needs 1 Level..." overlay
NAME_BOX_X = 1093                       # the name boxes' left edge (left of it: the upgrade's icon)
LEVEL_X = (1333, 1413)                  # the level / effect boxes (same as snowtab.COLUMN)
LIST_Y = (150, 930)                     # visible part of the list
EFFECT_DY = 33                          # effect box centre, below its level box's centre

# words that appear in refinery upgrade names: OCR words are snapped to these ("Oamage" -> "Damage")
VOCAB = """Unlock Unlocks a Boon Attack Damage Max Health Resource Resources Tap Auto Mine Chance Bauble Bar
Refining Armor Speed Crit Coin Income Cookie On Field Golden Spawn Time Gingerbread Enemy Sleigh Bell Regen
Dodge Holly Gem Needs Level In The Upgrade Upgrades Above Refineries Multiplier Ore Ores Bonus Snowflake
Snowflakes Drop Damage Rate Bomb Bombs Pet Pets Gain Cost Reduction""".split()
_VOCAB_L = {w.lower(): w for w in VOCAB}

# The names as the game shows them (Dec 10 2026), in list order. A row's OCR text is matched to these;
# a row not listed here (a new or newly unlocked upgrade) keeps its OCR text.
KNOWN = {
    "Gem Bar Upgrades": ["Unlock a Boon", "Attack Damage +5", "Max Health +15"],
    "Bauble Bar Upgrades": ["Resource Tap Damage +2", "Resource Auto Mine Chance +1%", "Attack Damage +1",
                            "Max Health +4", "Unlocks Auto Bauble Bar Refining", "Armor +1"],
    "Cookie Bar Upgrades": ["Attack Damage +2", "Refining Speed +10%", "Crit Chance +1%", "Coin Income +7%",
                            "Unlocks Auto Cookie Bar Refining", "Max Health +6"],
    "Gingerbread Bar Upgrades": ["Max Resources On Field +1", "Golden Resource Chance +0.5%", "Crit Damage +0.05x",
                                 "Resource Spawn Time -0.4s", "Unlocks Auto Gingerbread Refining",
                                 "Enemy Attack Damage -1"],
    "Sleigh Bell Bar Upgrades": ["Coin Income +10%", "Armor +1", "Health Regen +0.4/s", "Attack Time -0.02s",
                                 "Unlocks Auto Sleigh Bell Refining", "Dodge Chance +0.5%"],
    "Holly Bar Upgrades": ["Attack Damage +3", "Max Health +8", "Resource Tap Damage +4", "Coin Income 1.05x",
                           "Max Health 1.05x", "Unlocks Auto Holly Bar Refining"],
}
SECTIONS = ["Refineries"] + list(KNOWN)


def _ratio(a, b):
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def known_section(text):
    best = max(SECTIONS, key=lambda k: _ratio(text, k))
    return best if _ratio(text, best) >= 0.6 else None


def known_name(section, idx, text):
    """The listed name for row idx (0-based) of a section if the OCR text is close enough to it,
    else the closest listed name of that section, else the OCR text itself."""
    names = KNOWN.get(section, [])
    if idx < len(names) and _ratio(text, names[idx]) >= 0.5:
        return names[idx]
    best = max(names, key=lambda k: _ratio(text, k)) if names else None
    if best and _ratio(text, best) >= 0.75:
        return best
    return text


_engine = None


def _ocr_engine():
    global _engine
    if _engine is None:
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.globalization import Language
        _engine = OcrEngine.try_create_from_language(Language("en-US"))
    return _engine


def ocr_lines(bgr, scale=2.0):
    """Windows OCR of a BGR crop. -> [(y_centre, x_left, text)] in the crop's own pixels."""
    from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat, BitmapAlphaMode
    from winrt.windows.storage.streams import DataWriter
    big = cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    h, w = big.shape[:2]
    dw = DataWriter()
    dw.write_bytes(cv2.cvtColor(big, cv2.COLOR_BGR2BGRA).tobytes())
    bmp = SoftwareBitmap(BitmapPixelFormat.BGRA8, w, h, BitmapAlphaMode.PREMULTIPLIED)
    bmp.copy_from_buffer(dw.detach_buffer())

    async def rec():
        return await _ocr_engine().recognize_async(bmp)
    loop = asyncio.new_event_loop()
    try:
        res = loop.run_until_complete(rec())
    finally:
        loop.close()
    out = []
    for ln in res.lines:
        rs = [wd.bounding_rect for wd in ln.words]
        if not rs:
            continue
        y0, y1 = min(r.y for r in rs), max(r.y + r.height for r in rs)
        out.append(((y0 + y1) / 2 / scale, min(r.x for r in rs) / scale, ln.text))
    return out


def fix_words(text):
    out = []
    for wd in text.split():
        if re.search(r"\d", wd) or wd.lower() in _VOCAB_L:
            out.append(_VOCAB_L.get(wd.lower(), wd))
            continue
        m = difflib.get_close_matches(wd.lower(), _VOCAB_L.keys(), n=1, cutoff=0.7)
        out.append(_VOCAB_L[m[0]] if m else wd)
    return " ".join(out).replace("0amage", "Damage")


def _strip(img, L, xr):
    x0, y0, x1, y1 = L.box((xr[0], LIST_Y[0], xr[1], LIST_Y[1]))
    return img[max(0, y0):y1, max(0, x0):x1], max(0, y0)


def _ref_y(L, y_px):
    return (y_px - L.box((0, 0, 1, 1))[1]) / L.s


def _read_line(img, L, yc, G):
    """snowtab._read_line, plus a 0/6 check: in this pixel font a 6 is open on its upper right,
    where a 0 has its solid side (measured: 0 >= 0.42 bright there, 6 <= 0.24)."""
    import stats
    runs = stats._row_runs(img, L, yc, snowtab.COLUMN, flake_check=True)
    if not runs or len(runs) != 1:
        return None
    out, worst = "", 0.0
    for c in runs[0]:
        ch, e = G.classify(c)
        if ch in "06":
            H, W = c.shape[:2]
            ch = "0" if float(c[int(H * 0.2):int(H * 0.45), int(W * 0.7):].mean()) >= 0.32 else "6"
        out += ch
        worst = max(worst, e)
    return out if worst <= stats.MAX_ERR else None


def read_levels(img, L, G):
    """-> [(y, level, max)] of the visible rows' "level/max" boxes (as snowtab.read_boxes)."""
    G = G if isinstance(G, snowtab.BoxGlyphs) else snowtab.BoxGlyphs(G)
    lines = snowtab._lines(img, L)
    out = []
    for i, y in enumerate(lines):
        if i > 0 and 26 <= y - lines[i - 1] <= 40:
            continue                                     # a lower (effect) box
        t = _read_line(img, L, y, G)
        if t and "/" in t:
            a, _, b = t.partition("/")
            if a.isdigit() and b.isdigit() and int(a) <= int(b):
                out.append((y, int(a), int(b)))
    return out


def read_screen(img, L, G):
    """One screenful. -> dict with 'headings' [(y, text)], 'locked' [y], 'rows' [(y, level, max, name, effect)],
    y in reference px (the level box's centre for rows)."""
    reg, oy = _strip(img, L, NAME_X)
    raw = sorted((_ref_y(L, oy + y), x, t) for y, x, t in ocr_lines(reg))
    # OCR can split one line into pieces ("Needs" + "1 Level In The"): join pieces on the same line,
    # but keep the name boxes' text apart from the icons and headings left of them
    lines = []
    for y, x, t in sorted(raw, key=lambda z: (round(z[0] / 6), z[1])):
        if lines and abs(lines[-1][0] - y) < 5 and (lines[-1][1] < (NAME_BOX_X - NAME_X[0]) * L.s) ==                 (x < (NAME_BOX_X - NAME_X[0]) * L.s):
            ly, lx, lt = lines[-1]
            lines[-1] = (ly, lx, lt + " " + t)
        else:
            lines.append((y, x, t))
    name_x = (NAME_BOX_X - NAME_X[0]) * L.s       # where the name boxes begin, in strip px (left: icons)
    headings, locked, names = [], [], []
    for y, x, t in lines:
        t2 = fix_words(t)
        sec = known_section(t2) if ("Upgrades" in t2 or "Refiner" in t2 or "Bar" in t2) and x < name_x else None
        if sec:
            headings.append((y, sec))
        elif "Needs" in t2 and "Level" in t2:
            locked.append(y)
        elif x >= name_x - 4:
            names.append((y, x, t2))
    eff_ocr = None
    up = snowtab.upper_lines(img, L)
    all_lines = snowtab._lines(img, L)
    rows = []
    for y, a, b in read_levels(img, L, G):
        # the name box spans the level box and the effect box: its text lines sit between y-22 and y+55;
        # words on (about) the same line are put in left-to-right order
        ls = sorted((round(ny / 6), nx, t) for ny, nx, t in names if y - 22 <= ny <= y + EFFECT_DY + 22)
        nm = " ".join(t for _, _, t in ls)
        # effect: the lower box, read with the digit reader (+12%, 1.40x, -0.16s, +3.6/s ...);
        # words ("Owned", "1 Boon") with OCR
        eff = ""
        low = [ly for ly in all_lines if 26 <= ly - y <= 40 and ly not in up]
        if low:
            eff = snowtab._read_line(img, L, low[0], G) or ""
        if not eff:
            if eff_ocr is None:
                reg, oy = _strip(img, L, LEVEL_X)
                eff_ocr = [(_ref_y(L, oy + ey), t) for ey, ex, t in ocr_lines(reg, 3.0)]
            words = [fix_words(t) for ey, t in eff_ocr if abs(ey - (y + EFFECT_DY)) <= 12]
            if words and re.fullmatch(r"Owned|\d+ Boons?", words[0]):
                eff = words[0]
        rows.append((y, a, b, nm, eff))
    return {"headings": headings, "locked": locked, "rows": rows}


THUMB_X = (1682, 1688)                  # the list's scrollbar thumb (a faint lighter strip)
THUMB_BG_X = (1669, 1675)               # plain panel just left of it, to compare with
TRACK_Y = (196, 930)                    # where the thumb can be


def thumb(img, L):
    """-> (top, bottom) of the scrollbar thumb in reference px, or None."""
    x0, y0, x1, y1 = L.box((THUMB_X[0], TRACK_Y[0], THUMB_X[1], TRACK_Y[1]))
    b0, _, b1, _ = L.box((THUMB_BG_X[0], TRACK_Y[0], THUMB_BG_X[1], TRACK_Y[1]))
    g = cv2.cvtColor(img[y0:y1], cv2.COLOR_BGR2GRAY).astype(np.int16)
    diff = g[:, x0:x1].mean(axis=1) - g[:, b0:b1].mean(axis=1)
    ys = np.where(diff > 12)[0]
    if len(ys) < 40 * L.s:
        return None
    return (_ref_y(L, y0 + ys.min()), _ref_y(L, y0 + ys.max()))


def at_bottom(t):
    return bool(t) and t[1] >= TRACK_Y[1] - 12


def on_refinery_tab(img, L):
    """True if a Refinery-list heading ("Refineries", "Gem Bar Upgrades" ...) is on screen."""
    reg, _ = _strip(img, L, NAME_X)
    return any(known_section(fix_words(t)) for _, _, t in ocr_lines(reg)
               if "Refiner" in t or "Upgrad" in t or "Bar" in t)


def list_sig(img, L):
    x0, y0, x1, y1 = L.box((NAME_X[0], LIST_Y[0], LEVEL_X[1], LIST_Y[1]))
    return cv2.resize(cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY), (60, 78)).astype(np.int16)


def sig_diff(a, b):
    return float(np.abs(a - b).mean())


# Today's list, in order, as tokens the screens are matched against: ("H", section) for a heading,
# ("R", section, name, max) for an upgrade row, ("L", section) for a locked row.
KNOWN_MAX = {
    "Gem Bar Upgrades": [10, 15, 15],
    "Bauble Bar Upgrades": [10, 18, 20, 20, 1, 15],
    "Cookie Bar Upgrades": [15, 10, 15, 15, 1, 8],
    "Gingerbread Bar Upgrades": [6, 10, 20, 5, 1, 10],
    "Sleigh Bell Bar Upgrades": [10, 15, 15, 8, 1, 15],
    "Holly Bar Upgrades": [15, 12, 10, 10, 5, 1],
}
LOCKED = {"Gem Bar Upgrades": 6}        # rows hidden behind "Needs 1 Level In The Upgrade Above"


def known_list():
    out = [("H", "Refineries")]
    for sec, names in KNOWN.items():
        out.append(("H", sec))
        out += [("R", sec, n, m) for n, m in zip(names, KNOWN_MAX[sec])]
        out += [("L", sec)] * LOCKED.get(sec, 0)
    return out


def _score(tok, g):
    """How well something read on screen fits a place in the known list."""
    if tok[0] == "H" or g[0] == "H":
        return 3.0 if tok[0] == g[0] == "H" and tok[1] == g[1] else -2.0
    if tok[0] == "L":
        return 1.0 if g[0] == "L" else -1.0
    _, a, b, nm = tok                                    # a row: (R, level, max, OCR name)
    if g[0] == "L":
        return 0.0                                       # a locked row that has been unlocked since
    sc = (_ratio(nm, g[2]) - 0.5) * 4 if nm else 0.0
    return sc + (0.5 if b == g[3] else -0.5)


def place(tokens, glist):
    """Line one screenful's tokens (top to bottom) up with the known list, in order, allowing
    skipped places. -> ([list index per token], score per token) ."""
    n, m = len(tokens), len(glist)
    if not n:
        return [], 0.0
    S = [[_score(t, g) for g in glist] for t in tokens]
    f = [S[0][:]] + [[-1e9] * m for _ in range(n - 1)]
    back = [[None] * m for _ in range(n)]
    for i in range(1, n):
        best, arg = -1e9, None
        for j in range(m):
            # best previous place j' < j, paying 0.5 for every known place skipped in between
            if j >= 1:
                cand = f[i - 1][j - 1]
                if cand > best:
                    best, arg = cand, j - 1
            f[i][j] = S[i][j] + best if arg is not None else -1e9
            back[i][j] = arg
            best -= 0.5                                  # one more place skipped for the next j
    j = max(range(m), key=lambda q: f[n - 1][q])
    total = f[n - 1][j]
    idx = [0] * n
    for i in range(n - 1, -1, -1):
        idx[i] = j
        j = back[i][j] if i else j
    return idx, total / n


class Collector:
    """Gathers screenfuls into the whole list. Each screenful is placed in the known list by what
    it shows (headings, names, maxes, locked rows), so how far the list scrolled doesn't matter."""

    def __init__(self):
        self.glist = known_list()
        self.votes = {}                 # list index -> [(level, max, ocr name, distance from mid)]
        self.locked_seen = set()
        self.screens = self.placed = 0

    def add(self, img, L, G):
        s = read_screen(img, L, G)
        mid = (LIST_Y[0] + LIST_Y[1]) / 2
        items = ([(y, ("H", t)) for y, t in s["headings"]] + [(y, ("L",)) for y in s["locked"]]
                 + [(y, ("R", a, b, nm)) for y, a, b, nm, _ in s["rows"]])
        items.sort(key=lambda z: z[0])
        self.screens += 1
        idx, avg = place([t for _, t in items], self.glist)
        if not items or avg < 0.8:
            return True                                  # couldn't place this screen with confidence: skip it
        self.placed += 1
        for (y, tok), j in zip(items, idx):
            g = self.glist[j]
            if tok[0] == "R" and g[0] in ("R", "L") and _score(tok, g) > 0:
                self.votes.setdefault(j, []).append((tok[1], tok[2], tok[3], abs(y - mid)))
            elif tok[0] == "L" and g[0] == "L":
                self.locked_seen.add(j)
        return True

    @staticmethod
    def _vote(vals):
        """Most reads agreeing wins; a tie goes to the read made nearest the screen's middle."""
        if not vals:
            return None
        cnt = {}
        for v, _ in vals:
            cnt[v] = cnt.get(v, 0) + 1
        return max(cnt, key=lambda v: (cnt[v], -min(dm for x, dm in vals if x == v)))

    def result(self):
        """-> [{'section','name','level','max','effect'}] top to bottom, or None if too little was read."""
        out, unread, n_in = [], 0, {}
        for j, g in enumerate(self.glist):
            if g[0] == "H" or g[1] == "Refineries":
                continue
            sec = g[1]
            n_in[sec] = n_in.get(sec, 0) + 1
            vs = self.votes.get(j, [])
            if g[0] == "R":
                good = [v for v in vs if v[1] == g[3]] or vs  # reads showing the known max first
                lvl = self._vote([((v[0], v[1]), v[3]) for v in good])
                if lvl is None:
                    unread += 1
                    out.append({"section": sec, "name": g[2], "level": "", "max": "", "effect": "(not read)"})
                    continue
                out.append({"section": sec, "name": g[2], "level": lvl[0], "max": lvl[1],
                            "effect": effect_of(g[2], lvl[0]) or ""})
            else:                                        # a locked place
                if vs:                                   # unlocked since: keep what OCR read
                    lvl = self._vote([((v[0], v[1]), v[3]) for v in vs])
                    nm = self._vote([(v[2], v[3]) for v in vs if v[2]]) or f"(new row {n_in[sec]})"
                    out.append({"section": sec, "name": fix_words(nm), "level": lvl[0], "max": lvl[1],
                                "effect": effect_of(nm, lvl[0]) or ""})
                else:
                    out.append({"section": sec, "name": f"(locked row {n_in[sec]}: needs the upgrade above)",
                                "level": "", "max": "", "effect": ""})
        if unread > 2 or not self.placed:
            return None
        return out


def effect_of(name, level):
    """The effect box's text worked out from the name's per-level step and the level, the way the
    game shows it: "Attack Damage +1" at 14 -> "+14", "Coin Income 1.05x" at 8 -> "1.40x",
    "Attack Time -0.02s" at 8 -> "-0.16s". None if the name has no step (e.g. "Unlocks ...")."""
    if not isinstance(level, int):
        return None
    m = re.search(r"\s([-+])([\d.]+)(%|x|s|/s)?$", name)
    if m:
        v = round(float(m.group(2)) * level, 4)
        return f"{m.group(1)}{v:g}{m.group(3) or ''}"
    m = re.search(r"\s(\d+\.\d+)x$", name)                 # a multiplier: "1.05x" per level
    if m:
        return f"{1 + (float(m.group(1)) - 1) * level:.2f}x"
    if name.startswith("Unlocks "):
        return "Owned" if level else "Not owned"
    if name == "Unlock a Boon":
        return f"{level} Boon" + ("s" if level != 1 else "")
    return None


# ---------------------------------------------------------------- display-only totals
def totals(rows):
    """From what was read, for the log only: the Max Health multiplier and the enemy debuffs."""
    mult, deb = 1.0, {}
    for r in rows:
        nm, eff = r["name"], r["effect"]
        if nm.startswith("Max Health") and nm.endswith("x"):
            m = re.match(r"([\d.]+)x$", eff)
            if m:
                mult *= float(m.group(1))
        elif nm.startswith("Enemy "):
            m = re.match(r"[-+]?[\d.]+", eff)
            if m:
                stat = re.sub(r"\s*[-+][\d.]+[%x]?$", "", nm[6:]).strip()
                deb[stat] = deb.get(stat, 0.0) + float(m.group(0))
    return mult, deb
