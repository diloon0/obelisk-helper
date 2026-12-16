"""Reads the seasonal event's resource bar (icon + number pairs, may wrap to 2 rows).

Resources are identified by their icon (colour template match), numbers by
digit templates. Templates live in ./templates/bar/ and are created by
build_templates() from screenshots whose values are known.
"""
import os, json
import numpy as np
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
TDIR = os.path.join(HERE, "templates", "bar")
# Bar region in the reference layout (1740x1080 window, canvas at (164,63), 1524 wide; scale 1.0 here)
BAR = (1058, 161, 1482, 196)                 # bottom stops above the bar's edge (a 2nd row's shadows touch it)
BG = np.array([82, 81, 107], np.int16)       # mauve, BGR
REF_PITCH = 7.4                              # digit pitch in px at reference scale
GLYPH = (10, 18)                              # canonical glyph size (w, h) for matching
ICON = (20, 20)                              # canonical icon size


def _mask(reg):
    return (np.abs(reg.astype(np.int16) - BG).sum(axis=2) > 60).astype(np.uint8)


def _pieces(bgr, L):
    """Connected pieces of the bar, each tagged icon/text, in reading order."""
    x0, y0, x1, y1 = L.box(BAR)
    reg = bgr[y0:y1, x0:x1]
    m = _mask(reg)
    hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)
    # Icons on stacked rows can touch, so cut the mask between text rows first.
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    cys = sorted(st[i][1] + st[i][3] / 2 for i in range(1, n)
                 if st[i][3] < 16 * L.s and st[i][2] < 20 * L.s and hsv[..., 1][lab == i].mean() < 60)
    centres = []
    for c in cys:
        if not centres or c - centres[-1][-1] > 8 * L.s:
            centres.append([c])
        else:
            centres[-1].append(c)
    centres = [np.mean(c) for c in centres]
    for a, b in zip(centres, centres[1:]):
        m[int(round((a + b) / 2)), :] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    out = []
    for i in range(1, n):
        x, y, w, h, a = (int(v) for v in st[i])
        if a < 12 * L.s ** 2 or h < 6 * L.s:
            if 2 * L.s <= w <= 4.5 * L.s and 2 * L.s <= h <= 4.5 * L.s and a >= 3 * L.s ** 2:
                # maybe a decimal point ("1.56m"): only used if it sits between two digits (see _split_dot)
                if float(cv2.cvtColor(reg[y:y + h, x:x + w], cv2.COLOR_BGR2HSV)[..., 1].mean()) < 60:
                    out.append({"kind": "dot", "x": x, "y": y, "w": w, "h": h, "cy": y + h / 2, "lab": i})
            continue
        sat = float(hsv[..., 1][lab == i].mean())
        if sat > 60 and h < 12 * L.s:
            continue        # a coloured sliver, not an icon (corruption's purple band peeks in under the bar)
        kind = "icon" if (sat > 60 and w >= 11 * L.s) else "text"
        out.append({"kind": kind, "x": x, "y": y, "w": w, "h": h, "cy": y + h / 2, "lab": i})
    # rows: group by vertical centre
    out.sort(key=lambda p: p["cy"])
    rows, cur = [], []
    for p in out:
        if cur and abs(p["cy"] - np.mean([q["cy"] for q in cur])) > 8 * L.s:
            rows.append(cur); cur = []
        cur.append(p)
    if cur:
        rows.append(cur)
    ordered = [p for r in rows for p in sorted(r, key=lambda p: p["x"])]
    return reg, {"grey": cv2.cvtColor(reg, cv2.COLOR_BGR2GRAY)}, lab, ordered


H = GLYPH[1]


def _run_image(m, lab, run):
    """Binary image of a number (all its text pieces), resized to height H keeping aspect."""
    x0 = min(p["x"] for p in run); x1 = max(p["x"] + p["w"] for p in run)
    y0 = min(p["y"] for p in run); y1 = max(p["y"] + p["h"] for p in run)
    # Digits are light grey with a dark drop shadow; keep only the light strokes.
    grey = m["grey"][y0:y1, x0:x1].astype(np.float32)
    sub = np.clip((grey - 125) / 70, 0, 1)
    sub[~np.isin(lab[y0:y1, x0:x1], [p["lab"] for p in run])] = 0
    ys = np.where(sub.max(axis=1) > 0.3)[0]
    if len(ys):
        sub = sub[ys[0]:ys[-1] + 1]
    w = max(1, int(round(sub.shape[1] * H / sub.shape[0])))
    return cv2.resize(sub, (w, H), interpolation=cv2.INTER_AREA)


def _stacked(T):
    """Every digit example in one array (built once, rebuilt only if the examples change), so a
    cell is compared with all of them in a single numpy step instead of one Python loop per digit."""
    key = tuple((d, t.shape) for d, t in T.digits.items())
    st = getattr(T, "_stack", None)
    if st is None or st[0] != key:
        labels = list(T.digits)
        arr = np.concatenate([T.digits[d] for d in labels])
        starts = np.cumsum([0] + [len(T.digits[d]) for d in labels])[:-1]
        st = T._stack = (key, labels, arr, starts, np.empty_like(arr))
    return st


def _best_digit(c, T):
    """Nearest neighbour over every stored example of every digit."""
    _, labels, arr, starts, buf = _stacked(T)
    # one reused buffer, worked on in place: fresh temporaries the size of all the examples fell
    # out of the CPU cache and made this 5x slower (only the engine thread reads the bar)
    np.subtract(arr, np.asarray(c, dtype=arr.dtype), out=buf)
    np.abs(buf, out=buf)
    per = np.minimum.reduceat(buf.reshape(len(buf), -1).mean(axis=1), starts)
    i = int(np.argmin(per))                  # (first of equals, as before)
    return labels[i], float(per[i])


def _best_digit2(c, T):
    """_best_digit, plus the error of the best example of any *other* digit."""
    _, labels, arr, starts, buf = _stacked(T)
    np.subtract(arr, np.asarray(c, dtype=arr.dtype), out=buf)
    np.abs(buf, out=buf)
    per = np.minimum.reduceat(buf.reshape(len(buf), -1).mean(axis=1), starts)
    order = np.argsort(per, kind="stable")
    i = int(order[0])
    return labels[i], float(per[i]), float(per[order[1]]) if len(order) > 1 else 9.0


# A digit that isn't a near-exact match must beat every other digit clearly, or the number counts as
# unread this time (the bar takes the middle of several reads, so it just waits for a clean one).
# Dec 16, two-row corruption bar: 602 read as 802, 3388 as 3380, 8 as 0 - each by a margin under
# 1.3x, while every right digit won by over 1.5x or matched within 0.05.
CLEAR_ERR, CLEAR_MARGIN = 0.05, 1.4


def _cells(m, lab, run, s, T=None):
    """One normalised cell per digit. Each text piece (glyph + its shadow) is split by
    width into digit-sized cells; the cell keeps the stroke's position, so a narrow
    '1' stays narrow. Joined pieces (two digits touching) are cut where the two halves
    best match known digits when T is given; without T (learning) they yield None."""
    y0 = min(p["y"] for p in run); y1 = max(p["y"] + p["h"] for p in run)
    grey = m["grey"].astype(np.float32)

    def cell(p, a, b):
        g = np.clip((grey[y0:y1, a:b] - 125) / 70, 0, 1)
        g[lab[y0:y1, a:b] != p["lab"]] = 0
        # align on the bright strokes: crop to them, scale by height only, centre horizontally
        ys, xs = np.where(g > 0.3)
        if len(xs) == 0:
            return np.zeros(GLYPH[::-1], np.float32)
        g = g[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        W, Hh = GLYPH
        if g.shape[1] >= 0.4 * g.shape[0]:
            # normal-width digit: stretch to the full cell. The same digit renders 9-12 px
            # wide depending on where it lands on screen pixels, so width carries no meaning.
            return cv2.resize(g, (W, Hh), interpolation=cv2.INTER_AREA)
        w = max(1, min(W, int(round(g.shape[1] * Hh / g.shape[0]))))   # narrow ('1'): keep it narrow
        g = cv2.resize(g, (w, Hh), interpolation=cv2.INTER_AREA)
        out = np.zeros((Hh, W), np.float32)
        o = (W - w) // 2
        out[:, o:o + w] = g
        return out

    out = []
    for p in sorted(run, key=lambda p: p["x"]):
        k = max(1, int(round(p["w"] / (REF_PITCH * s))))
        x, w = p["x"], p["w"]
        if k == 1:
            out.append(cell(p, x, x + w)); continue
        if T is None or not T.digits:
            out.extend([None] * k); continue
        if k == 2:
            mid = w // 2; best = None
            for c in range(max(3, mid - 4), min(w - 3, mid + 5)):
                l, r = cell(p, x, x + c), cell(p, x + c, x + w)
                cost = _best_digit(l, T)[1] + _best_digit(r, T)[1]
                if best is None or cost < best[0]:
                    best = (cost, l, r)
            out.extend(best[1:]); continue
        if k == 3:           # 3 touching ("56m"): the two cuts that best match known characters
            t = w / 3; best = None
            for c1 in range(max(3, int(t) - 3), int(t) + 4):
                for c2 in range(max(c1 + 3, int(2 * t) - 3), min(w - 3, int(2 * t) + 4)):
                    cs = [cell(p, x, x + c1), cell(p, x + c1, x + c2), cell(p, x + c2, x + w)]
                    cost = sum(_best_digit(c, T)[1] for c in cs)
                    if best is None or cost < best[0]:
                        best = (cost, cs)
            out.extend(best[1]); continue
        for j in range(k):   # 4+ touching digits: equal split
            out.append(cell(p, x + int(round(j * w / k)), x + int(round((j + 1) * w / k))))
    return out


def _norm_glyph(g):
    return cv2.resize(g.astype(np.float32), GLYPH, interpolation=cv2.INTER_AREA)


def _read_run(img, T):
    """Best digit string for a run image via DP over all segmentations. -> (str, avg error)"""
    W = img.shape[1]
    empty = img.max(axis=0) < 0.15
    INF = 1e9
    best = [INF] * (W + 1); back = [None] * (W + 1); best[0] = 0.0
    widths = range(max(2, int(H * 0.25)), int(H * 0.85) + 1)
    for x in range(1, W + 1):
        if empty[x - 1] and best[x - 1] < best[x]:
            best[x], back[x] = best[x - 1], (x - 1, None, 0)
        for w in widths:
            a = x - w
            if a < 0 or best[a] >= INF or empty[a] or empty[x - 1]:
                continue
            n = _norm_glyph(img[:, a:x])
            d, e = min(((d, float(np.abs(n - t).mean())) for d, t in T.digits.items()), key=lambda z: z[1])
            c = best[a] + e * w + 0.6       # small per-glyph cost discourages over-splitting
            if c < best[x]:
                best[x], back[x] = c, (a, d, e)
    if best[W] >= INF:
        return None, 1.0
    s, errs, x = [], [], W
    while x > 0:
        a, d, e = back[x]
        if d is not None:
            s.append(d); errs.append(e)
        x = a
    return "".join(reversed(s)), (float(np.mean(errs)) if errs else 1.0)


def _split_dot(run, s):
    """-> (text pieces, digits before the decimal point or None). A dot counts only when it sits on
    the number's baseline between two of its digits; anything else (a drifting speck) is ignored."""
    text = [p for p in run if p["kind"] != "dot"]
    dots = [p for p in run if p["kind"] == "dot"]
    if not text or len(dots) != 1:
        return text, None
    d = dots[0]
    bottom = max(p["y"] + p["h"] for p in text)
    if not (min(p["x"] for p in text) < d["x"] < max(p["x"] for p in text)
            and abs(d["y"] + d["h"] - bottom) <= 3 * s):
        return text, None
    before = sum(max(1, int(round(p["w"] / (REF_PITCH * s)))) for p in text if p["x"] < d["x"])
    return text, before


def _norm_icon(reg, p):
    c = reg[p["y"]:p["y"] + p["h"], p["x"]:p["x"] + p["w"]]
    return cv2.resize(c, ICON, interpolation=cv2.INTER_AREA).astype(np.float32)


def _pairs(bgr, L):
    reg, m, lab, ps = _pieces(bgr, L)
    pairs, icon, run = [], None, []
    for p in ps + [None]:
        if p is None or p["kind"] == "icon":
            if icon is not None:
                pairs.append((icon, run))
            icon, run = p, []
        else:
            if icon is not None:
                run.append(p)
    return reg, m, lab, pairs


class Templates:
    def __init__(self):
        self.digits, self.icons, self.names = {}, {}, {}
        self.cdigits = {}      # corruption mode's bar: its own digit examples (see read_bar)
        self.load()

    def load(self):
        if not os.path.isdir(TDIR):
            return
        for f in os.listdir(TDIR):
            if f.startswith("digit_c_") and f.endswith(".npy"):
                self.cdigits[f[8:-4]] = np.load(os.path.join(TDIR, f))
            elif f.startswith("digit_") and f.endswith(".npy"):
                self.digits[f[6:-4]] = np.load(os.path.join(TDIR, f))
            elif f.startswith("icon_") and f.endswith(".npy"):
                self.icons[f[5:-4]] = np.load(os.path.join(TDIR, f))

    def save_icon(self, key, arr):
        os.makedirs(TDIR, exist_ok=True)
        np.save(os.path.join(TDIR, f"icon_{key}.npy"), arr)
        self.icons[key] = arr


# Corruption mode recolours two icons: they count as the same resources as their normal-mode ones
# (so rates, the Collector table and the snowflake planner carry on as one resource each).
ALIASES = {"snowflakes_purple": "snowflakes", "coins_purple": "gems"}
CORRUPT_ICONS = ("snowflakes_purple", "coins_purple")

ICON_MAX_ERR = 45
DIGIT_MAX_ERR = 0.18


def _match_icon(ic, T):
    """-> (key, err, runner-up err). The runner-up is the best *other resource*: a resource can have
    several pictures ("ice", "ice~small", ...), and those don't make a match ambiguous."""
    errs = sorted((float(np.abs(ic - t).mean()), k) for k, t in T.icons.items())
    if not errs:
        return None, 1e9, 1e9
    base = lambda k: ALIASES.get(k.split("~")[0], k.split("~")[0])
    other = next((e for e, k in errs[1:] if base(k) != base(errs[0][1])), 1e9)
    return errs[0][1], errs[0][0], other


def new_icon_key(T):
    key = f"res_{len(T.icons) + 1}"
    while key in T.icons:
        key += "_"
    return key


def read_bar(bgr, L, T, learn_new=False, unknown=None):
    """-> list of (resource_key, value or None) in bar order.
    Unrecognised icons are skipped (and appended to `unknown` if given); with
    learn_new they're saved straight away as new resources ('res_N')."""
    reg, m, lab, pairs = _pairs(bgr, L)
    matched = [(icon, run, _norm_icon(reg, icon)) for icon, run in pairs]
    matched = [(icon, run, ic) + _match_icon(ic, T) for icon, run, ic in matched]
    # Corruption mode draws the bar's digits a little differently (and smaller on a crowded bar). Its
    # examples are kept apart and only used when the bar shows corruption's purple coin or snowflake,
    # so they can't sway normal-mode reads (an 8 there looked like a corruption 0).
    corrupt = any(k and k.split("~")[0] in CORRUPT_ICONS and e <= ICON_MAX_ERR for _, _, _, k, e, _ in matched)
    if corrupt and T.cdigits:
        ck = (tuple((d, t.shape) for d, t in T.digits.items()), tuple((d, t.shape) for d, t in T.cdigits.items()))
        D = getattr(T, "_corrupt_D", None)
        if D is None or D._key != ck:             # built once, not on every read
            D = type("D", (), {})()
            D._key = ck
            D.digits = {d: np.concatenate([T.digits[d], T.cdigits[d]]) if d in T.cdigits else T.digits[d]
                        for d in T.digits}
            T._corrupt_D = D
    else:
        D = T
    out = []
    for icon, run, ic, key, err, err2 in matched:
        if key is not None and err <= ICON_MAX_ERR and err2 < err * 1.25:
            continue                         # ambiguous between two known icons: skip
        if key is None or err > ICON_MAX_ERR:
            if unknown is not None:
                unknown.append(ic)
            if not learn_new:
                continue
            key = new_icon_key(T)
            T.save_icon(key, ic)
        val = None
        run, dot = _split_dot(run, L.s)
        if run and T.digits:
            ds, worst, close = [], 0.0, False
            for c in _cells(m, lab, run, L.s, D):
                d, e, e2 = _best_digit2(c, D)
                ds.append(d); worst = max(worst, e)
                close = close or (e > CLEAR_ERR and e2 < e * CLEAR_MARGIN)
            val = _value(ds, dot) if ds and worst < DIGIT_MAX_ERR and not close else None
        base = key.split("~")[0]             # "ice~small": the same resource drawn smaller (a crowded bar)
        out.append((ALIASES.get(base, base), val))
    return out


SUFFIX = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}


def _value(ds, dot=None):
    """Digits as read -> number. Big counts show shortened ("293k", "1.56m"): the letter may only
    come last, a decimal point only with a letter, and the number is rounded to the shown precision."""
    s = "".join(ds)
    mult = 1
    if s and s[-1] in SUFFIX:
        mult, s = SUFFIX[s[-1]], s[:-1]
    if not s.isdigit():
        return None
    if dot is not None:
        if mult == 1 or not 0 < dot < len(s):
            return None
        return int(round(float(s[:dot] + "." + s[dot:]) * mult))
    return int(s) * mult


def icon_image(key, T):
    """BGR uint8 image of a stored icon, for the UI."""
    return T.icons[key].clip(0, 255).astype(np.uint8)


def build_templates(samples, L_for):
    """samples: [(bgr, [values in bar order], [names in bar order])].
    Learns digit templates (averaged) and icon templates."""
    os.makedirs(TDIR, exist_ok=True)
    acc = {}
    names = {}
    T = Templates()
    for bgr, values, keys in samples:
        L = L_for(bgr)
        reg, m, lab, pairs = _pairs(bgr, L)
        assert len(pairs) == len(values), (len(pairs), values)
        for (icon, run), v, k in zip(pairs, values, keys):
            run, _ = _split_dot(run, L.s)
            v = str(v).replace(".", "")
            cells = _cells(m, lab, run, L.s)          # joined digits come back as None
            assert len(cells) == len(str(v)), (k, v, len(cells))
            for c, ch in zip(cells, str(v)):
                if c is not None:
                    acc.setdefault(ch, []).append(c)
            if k not in T.icons:
                T.save_icon(k, _norm_icon(reg, icon))
    for ch, lst in acc.items():
        np.save(os.path.join(TDIR, f"digit_{ch}.npy"), np.stack(lst))   # all examples (N, h, w)
    return sorted(acc)
