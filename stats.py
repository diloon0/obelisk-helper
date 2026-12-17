"""Reads the player's stats panel (opened by clicking the player health bar).

The panel lists 17 stats in fixed rows; values are right-aligned and use digits
plus . % x s / +. White (player) and green (resource) text are both found by
brightness. Characters are classified by nearest neighbour against the HUD
digit examples plus labelled examples from the stats panel (templates/stats/).
"""
import os, re, collections
import numpy as np
import cv2
import hud

HERE = os.path.dirname(os.path.abspath(__file__))
TDIR = os.path.join(HERE, "templates", "stats")
STATS = ["Attack Damage", "Armor", "Accuracy", "Dodge", "Crit Chance", "Crit Damage", "Lifesteal Ch.",
         "Lifesteal Amt.", "Health Regen", "Attack Time",
         # row 10 is the green "Resources" header
         "Spawn Time", "Max On Field", "Tap Damage", "Auto Mine", "Golden Chance", "Golden Multi", "Coin Bonus"]
LOWER_IS_BETTER = {"Attack Time", "Spawn Time"}   # upgrades make these smaller
ROWS = list(range(10)) + list(range(11, 18))
ROW0_Y, PITCH = 268.5, 23.31          # reference-layout row centres
X_RANGE = (1100, 1270)                 # where values can sit (right-aligned)
HEALTH_BAR = (1165, 240)               # click here to open / close the panel
OPEN_PROBE = (1080, 300, 1150, 420)    # dark when the panel is open, snowy when closed
GLYPH = (10, 18)
VALUE_RE = re.compile(r"^\+?\d+(\.\d+)?(%|x|s|/s)?$")
# expected shape of each stat's value (a misread that breaks the shape is rejected)
FORMAT = {"Attack Damage": r"\d+", "Armor": r"\d+", "Accuracy": r"\+\d+(\.\d+)?%", "Dodge": r"\d+(\.\d+)?%",
          "Crit Chance": r"\d+(\.\d+)?%", "Crit Damage": r"\d+(\.\d+)?x", "Lifesteal Ch.": r"\d+(\.\d+)?%",
          "Lifesteal Amt.": r"\d+(\.\d+)?%", "Health Regen": r"\d+(\.\d+)?/s", "Attack Time": r"\d+(\.\d+)?s",
          "Spawn Time": r"\d+(\.\d+)?s", "Max On Field": r"\d+", "Tap Damage": r"\d+",
          "Auto Mine": r"\d+(\.\d+)?%", "Golden Chance": r"\d+(\.\d+)?%", "Golden Multi": r"\d+(\.\d+)?x",
          "Coin Bonus": r"\d+(\.\d+)?%"}
MAX_ERR = 0.22


def _allowed(fmt):
    """Characters a stat's value can contain (digits + the literal symbols in its format)."""
    chars = set("0123456789") | {c for c in "%.x/s" if c in fmt.replace(r"\d", "")}
    if r"\+" in fmt:
        chars.add("+")
    return chars


# '5' and 's' look alike in this font: "50" was read as "s0". Only consider characters that can
# actually appear in each stat's value.
ALLOWED = {name: _allowed(f) for name, f in FORMAT.items()}


def panel_open(img, L):
    """Open = dark panel background AND its label text visible. (A wave-transition
    fade is dark too, but has no text, so it can't be mistaken for the panel.)"""
    x0, y0, x1, y1 = L.box(OPEN_PROBE)
    v = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)[..., 2]
    text = float((v > 150).mean())
    return float(np.median(v)) < 90 and 0.03 < text < 0.45


class Glyphs:
    def __init__(self):
        self.sets = {}
        for d, arr in hud.Digits().digits.items():
            self.sets[d] = [arr]
        if os.path.isdir(TDIR):
            for f in os.listdir(TDIR):
                if f.startswith("g_") and f.endswith(".npy"):
                    ch = {"dot": ".", "pct": "%", "slash": "/", "plus": "+", "dash": "-",
                          "rparen": ")"}.get(f[2:-4], f[2:-4])
                    self.sets.setdefault(ch, []).append(np.load(os.path.join(TDIR, f)))
        self.flat = {ch: np.concatenate(v) for ch, v in self.sets.items()}

    def classify(self, cell, allowed=None):
        best = min(((ch, float(np.abs(cell - t).mean(axis=(1, 2)).min())) for ch, t in self.flat.items()
                    if allowed is None or ch in allowed), key=lambda z: z[1])
        return best


def _cell(v, lab, labels, a, b, y0, y1):
    g = np.clip((v[y0:y1, a:b].astype(np.float32) - 125) / 70, 0, 1)
    g[~np.isin(lab[y0:y1, a:b], labels)] = 0
    ys, xs = np.where(g > 0.3)
    if len(xs) == 0:
        return None
    mark_mid = (ys.min() + ys.max()) / 2 / max(1, (y1 - y0))   # 0 = top of the text line, 1 = bottom
    g = g[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    W, H = GLYPH
    # keep tiny marks small and in place so they can't look like digits:
    # a dot sits on the baseline, a dash floats at mid-height
    if g.shape[0] < 0.4 * (y1 - y0):
        out = np.zeros((H, W), np.float32)
        if mark_mid < 0.7:                           # a dash: short horizontal bar
            out[H // 2 - 1:H // 2 + 2, 1:W - 1] = 1
        else:                                       # a dot
            out[H - 4:H, W // 2 - 2:W // 2 + 2] = 1
        return out
    if g.shape[1] >= 0.4 * g.shape[0]:
        return cv2.resize(g, (W, H), interpolation=cv2.INTER_AREA)
    w = max(1, min(W, int(round(g.shape[1] * H / g.shape[0]))))
    g = cv2.resize(g, (w, H), interpolation=cv2.INTER_AREA)
    out = np.zeros((H, W), np.float32)
    o = (W - w) // 2
    out[:, o:o + w] = g
    return out


def _row_cells(img, L, k):
    """Cells (left-to-right) of the value on panel row k, or None."""
    runs = _row_runs(img, L, ROW0_Y + PITCH * k, X_RANGE, flake_check=True)
    return runs[-1] if runs else None          # values are right-aligned: the last word


def _row_runs(img, L, yc, xr, flake_check, adaptive=False, min_word_h=None):
    """The words (runs of characters, split at spaces) on one panel row, each as a list of
    normalised cells, left to right. None if a snowflake covers the row. min_word_h (reference px):
    drop words shorter than that - specks, not text."""
    x0, y0, x1, y1 = L.box((xr[0], yc - 9, xr[1], yc + 9))
    reg = img[y0:y1, x0:x1]
    hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)
    h, sat, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    if flake_check:
        # a snowflake (cyan or gold) drifting over this row: skip the row for this read
        flake = (((h >= 88) & (h <= 104)) | ((h >= 5) & (h <= 32))) & (sat > 110) & (v > 150)
        if int(flake.sum()) > 12:
            return None
    if adaptive:
        # small grey text (pet levels): stretch contrast against the local background so faint
        # strokes survive the fixed thresholds below
        bg, hi = float(np.median(v)), float(np.percentile(v, 99))
        v = np.clip(110 + (v.astype(np.float32) - bg) * 120 / max(1.0, hi - bg), 0, 255).astype(np.uint8)
    # panel text is white or green; strongly red pixels are an enemy health bar showing through
    # the panel (its red edge used to be read as a '1' after the value, e.g. "+15%" -> "1")
    red = ((h <= 10) | (h >= 170)) & (sat > 100)
    m = ((v > 150) & ~red).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    ps = [dict(x=int(st[i][0]), y=int(st[i][1]), w=int(st[i][2]), h=int(st[i][3]), lab=i)
          for i in range(1, n) if st[i][4] >= 2]
    # drop the panel's right border and anything touching the band edges vertically (other rows)
    ps = [p for p in ps if p["h"] < 0.95 * reg.shape[0] and p["x"] + p["w"] < reg.shape[1] - 1]
    if not ps:
        return None
    # merge pieces that overlap horizontally into characters (e.g. the parts of '%')
    ps.sort(key=lambda p: p["x"])
    chars = []
    for p in ps:
        if chars and p["x"] <= chars[-1]["x1"] - 1:
            c = chars[-1]
            c["x1"] = max(c["x1"], p["x"] + p["w"]); c["labs"].append(p["lab"])
            c["y0"] = min(c["y0"], p["y"]); c["y1"] = max(c["y1"], p["y"] + p["h"])
        else:
            chars.append({"x0": p["x"], "x1": p["x"] + p["w"], "labs": [p["lab"]], "y0": p["y"], "y1": p["y"] + p["h"]})
    # split into words at spaces
    words = [[chars[0]]]
    for c in chars[1:]:
        if c["x0"] - words[-1][-1]["x1"] > 7 * L.s:
            words.append([c])
        else:
            words[-1].append(c)
    out = []
    for run in words:
        ty0 = min(c["y0"] for c in run); ty1 = max(c["y1"] for c in run)
        if min_word_h and ty1 - ty0 < min_word_h * L.s:
            continue
        cells = []
        for c in run:
            w = c["x1"] - c["x0"]
            k_split = max(1, int(round(w / (10.5 * L.s / 1.47)))) if w > 14 * L.s / 1.47 else 1
            for j in range(k_split):
                a = c["x0"] + int(round(j * w / k_split)); b = c["x0"] + int(round((j + 1) * w / k_split))
                cell = _cell(v, lab, c["labs"], a, b, ty0, ty1)
                if cell is not None:
                    cells.append(cell)
        if cells:
            out.append(cells)
    return out


def read_once(img, L, G, why=None):
    """-> {stat name: value string} for rows that read cleanly.
    If `why` is a dict, it gets the reason each other row failed: "covered" (a snowflake over it),
    "unclear" (a character didn't match any known glyph well) or the text read, if it doesn't look
    like a value for that stat."""
    out = {}
    for name, k in zip(STATS, ROWS):
        cells = _row_cells(img, L, k)
        if not cells:
            if why is not None:
                why[name] = "covered"
            continue
        s, worst = "", 0.0
        for c in cells:
            ch, e = G.classify(c, ALLOWED[name])
            s += ch; worst = max(worst, e)
        if worst <= MAX_ERR and re.fullmatch(FORMAT[name], s):
            out[name] = s
        elif why is not None:
            why[name] = "unclear" if worst > MAX_ERR else f"'{s}'"
    return out


def explain_missing(looks, got):
    """looks: [(values, why) per look at the panel]; got: the voted values.
    -> {missing stat: short reason}, e.g. "covered by snowflakes 4×, unclear 2×" or "reads disagreed: 3.3% ×2, 3.8% ×2"."""
    out = {}
    for name in STATS:
        if name in got:
            continue
        seen = collections.Counter(v.get(name) for v, _ in looks if name in v)
        fails = collections.Counter(w.get(name) for _, w in looks if name in w)
        parts = []
        if len(seen) == 1:
            parts.append(f"read clearly only once ({next(iter(seen))}), needs 2")
        elif seen:
            parts.append("reads disagreed: " + ", ".join(f"{v} ×{n}" for v, n in seen.most_common()))
        if fails.get("covered"):
            parts.append(f"covered by snowflakes {fails['covered']}×")
        if fails.get("unclear"):
            parts.append(f"unclear {fails['unclear']}×")
        odd = [w for w in fails if w not in ("covered", "unclear")]
        if odd:
            parts.append("read as " + ", ".join(odd[:3]))
        out[name] = ", ".join(parts) or "not seen"
    return out


def vote(reads):
    """Combine several reads: a value counts once it appears in at least two reads
    (snowflakes drifting over the panel spoil single rows in single reads)."""
    out = {}
    for name in STATS:
        c = collections.Counter(r[name] for r in reads if name in r)
        if c:
            val, n = c.most_common(1)[0]
            # must be seen at least twice AND be the clear majority of this row's reads
            if (n >= 2 and n > sum(c.values()) / 2) or (n == 1 and len(reads) == 1):
                out[name] = val
    return out


def number(s):
    m = re.search(r"\d+(\.\d+)?", s or "")
    return float(m.group()) if m else None


def learn(samples):
    """samples: [(img, L, {stat: true value string})]. Saves symbol + stats-digit examples."""
    acc = collections.defaultdict(list)
    for img, L, truth in samples:
        for name, k in zip(STATS, ROWS):
            if name not in truth:
                continue
            cells = _row_cells(img, L, k)
            if not cells or len(cells) != len(truth[name]):
                print("  skip", name, truth[name], None if not cells else len(cells))
                continue
            for c, ch in zip(cells, truth[name]):
                acc[ch].append(c)
    os.makedirs(TDIR, exist_ok=True)
    names = {".": "dot", "%": "pct", "/": "slash", "+": "plus", "-": "dash", ")": "rparen"}
    for ch, lst in acc.items():
        np.save(os.path.join(TDIR, f"g_{names.get(ch, ch)}.npy"), np.stack(lst))
    return sorted(acc)


# ================================================================ seasonal (snowflake) panel
# Opened by clicking the "Seasonal (Christmas)" bar under the playfield.
SEASONAL_BAR = (1200, 873)
SEASONAL_PROBE = (1300, 560, 1460, 640)      # right side: only the seasonal panel darkens it
SEASONAL_X = (1266, 1470)
SEASONAL_ROWS = {                            # reference-layout row centres
    "falls": 488.9, "golden_pct": 582.1, "rainbow_pct": 605.3, "golden_mult": 652.2,
    "rainbow_mult": 675.3, "auto_catch": 744.7, "blizzard": 767.9, "snowflakes": 814.8, "caught": 838.6}
SEASONAL_FORMAT = {"falls": r"\d+(\.\d+)?-\d+(\.\d+)?s", "golden_pct": r"\d+(\.\d+)?%",
                   "rainbow_pct": r"\d+(\.\d+)?%", "golden_mult": r"\d+x", "rainbow_mult": r"\d+x\)",
                   "auto_catch": r"\d+%", "blizzard": r"\d+(\.\d+)?%", "snowflakes": r"\d+", "caught": r"\d+"}


def seasonal_open(img, L):
    x0, y0, x1, y1 = L.box(SEASONAL_PROBE)
    v = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)[..., 2]
    text = float((v > 150).mean())
    return float(np.median(v)) < 90 and 0.005 < text < 0.45


def read_seasonal_once(img, L, G):
    """-> {field: value string}; for each row, the first word that is a clean value."""
    out = {}
    for key, yc in SEASONAL_ROWS.items():
        runs = _row_runs(img, L, yc, SEASONAL_X, flake_check=False)
        if runs is None:
            continue
        for cells in runs:
            s, worst = "", 0.0
            for c in cells:
                ch, e = G.classify(c)
                s += ch; worst = max(worst, e)
            if worst <= MAX_ERR and re.fullmatch(SEASONAL_FORMAT[key], s):
                out[key] = s
                break
        else:
            if runs and key == "blizzard":
                out[key] = "not owned"               # text present but no number: "Not Owned"
    return out


def vote_seasonal(reads):
    out = {}
    for key in SEASONAL_ROWS:
        c = collections.Counter(r[key] for r in reads if key in r)
        if c:
            val, n = c.most_common(1)[0]
            if n >= 2 and n > sum(c.values()) / 2:
                out[key] = val
    return out


def seasonal_levels(v):
    """Snowflake upgrade levels worked out from the seasonal panel, or None if anything is
    missing or doesn't come out as a whole level (then we don't trust the read)."""
    need = ["falls", "golden_pct", "rainbow_pct", "golden_mult", "rainbow_mult", "auto_catch", "blizzard"]
    if any(k not in v for k in need):
        return None

    def whole(x, cap):
        r = round(x)
        return r if abs(x - r) < 0.08 and 0 <= r <= cap else None

    fast = float(v["falls"].split("-")[0])                   # 12 s / (1 + 5% per level)
    snowfall = whole((12 / fast - 1) / 0.05, 20)
    auto = whole(float(v["auto_catch"][:-1]) / 4, 25)
    gold_total = float(v["golden_pct"][:-1]) + float(v["rainbow_pct"][:-1])
    gold = whole(gold_total / 2, 15)
    rainbow = whole(float(v["rainbow_pct"][:-1]) / gold_total * 100, 10) if gold_total else 0
    gmult = int(v["golden_mult"][:-1])
    gm = whole(gmult - 5, 10)
    rm = whole(int(v["rainbow_mult"][:-2]) / gmult - 5, 15)    # "Effective" = golden x rainbow
    bonus = 0 if v["blizzard"] == "not owned" else 1
    lv = [auto, snowfall, gold, gm, rainbow, rm, bonus]
    return None if any(x is None for x in lv) else lv


def learn_seasonal(samples):
    """samples: [(img, L, {field: true value string})] - adds examples for new symbols."""
    acc = collections.defaultdict(list)
    for img, L, truth in samples:
        for key, val in truth.items():
            runs = _row_runs(img, L, SEASONAL_ROWS[key], SEASONAL_X, flake_check=False)
            hit = [r for r in (runs or []) if len(r) == len(val)]
            if not hit:
                print("  skip", key, val, [len(r) for r in runs or []]); continue
            for c, ch in zip(hit[-1] if key == "rainbow_mult" else hit[0], val):
                acc[ch].append(c)
    os.makedirs(TDIR, exist_ok=True)
    names = {".": "dot", "%": "pct", "/": "slash", "+": "plus", "-": "dash", ")": "rparen"}
    for ch, lst in acc.items():
        f = os.path.join(TDIR, f"g_{names.get(ch, ch)}.npy")
        old = np.load(f) if os.path.exists(f) else None
        arr = np.stack(lst)
        np.save(f, arr if old is None else np.concatenate([old, arr]))
    return sorted(acc)
