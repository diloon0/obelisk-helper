"""Reads your gem count from the game's top bar.

The text is the game's pixel font, so pieces are found by brightness. Digits are classified by
nearest neighbour against labelled examples stored in templates/hud/.
"""
import os
import numpy as np
import cv2
import readers

HERE = os.path.dirname(os.path.abspath(__file__))
TDIR = os.path.join(HERE, "templates", "hud")
REF_PITCH = 7.4                        # digit pitch in px at reference scale
GLYPH = (10, 18)                       # canonical glyph size (w, h) for matching
GEM_MAX_ERR, GEM_MARGIN = 0.25, 1.2
GEM_EXACT, GEM_RIVAL = 0.04, 0.08         # against the gem count's own digit examples (see read_gems)
GEM_BOX = (590, 121, 698, 142)         # the gem count in the game's top bar (right-aligned, left of the gem icon)


class Digits:
    def __init__(self):
        self.digits = {}
        if os.path.isdir(TDIR):
            for f in os.listdir(TDIR):
                if f.startswith("digit_") and f.endswith(".npy"):
                    self.digits[f[6:-4]] = np.load(os.path.join(TDIR, f))
        self.gem = []                         # [(digit, example)] made from the gem count itself
        g = os.path.join(TDIR, "gem_digits.npz")
        if os.path.exists(g):
            with np.load(g) as z:
                self.gem = [(k, z[k]) for k in sorted(z.files)]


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


def _gem_exact(cells, D):
    """The number, if every digit is a near-exact copy of one of the gem count's own examples and
    nowhere near any other, else None."""
    out = ""
    for c in cells:
        if c is None or len(D.gem) < 10:
            return None
        e = sorted((float(np.abs(t - c).mean()), k) for k, t in D.gem)
        if e[0][0] > GEM_EXACT or e[1][0] < GEM_RIVAL:
            return None
        out += e[0][1]
    return int(out) if out else None


def _pieces(img, L, box):
    x0, y0, x1, y1 = L.box(box)
    reg = img[max(0, y0):y1, max(0, x0):x1]
    if reg.size == 0:
        return None
    grey = cv2.cvtColor(reg, cv2.COLOR_BGR2GRAY)
    sat = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)[..., 1]
    m = ((grey > 150) & (sat < 80)).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    ps = [dict(x=int(st[i][0]), y=int(st[i][1]), w=int(st[i][2]), h=int(st[i][3]), a=int(st[i][4]), lab=i)
          for i in range(1, n) if st[i][4] >= 3 and st[i][3] >= 1 and st[i][2] < 40 * L.s]
    return sorted(ps, key=lambda p: p["x"]), grey, lab


def read_gems(img, L, D):
    """Your gem count from the game's top bar -> int or None."""
    # The farming tasks' reader knows every digit at every window size (Dec 23: over Parsec, any count with an
    # 8 or a 9 in it went unread by the one below). The box ends before the gem icon, which would look like a dot.
    t = readers.text(img, L, (*GEM_BOX[:2], GEM_BOX[2] - 2.5, GEM_BOX[3]))
    if t and t.isdigit():
        return int(t)
    r = _pieces(img, L, GEM_BOX)
    if not r:
        return None
    ps, grey, lab = r
    ps = [p for p in ps if p["h"] >= 9 * L.s]
    if not ps:
        return None
    base = float(np.median([p["y"] + p["h"] for p in ps]))
    ps = [p for p in ps if abs(p["y"] + p["h"] - base) <= 2 * L.s]
    for a, b in zip(ps, ps[1:]):                  # one number: no word gaps
        if b["x"] - (a["x"] + a["w"]) > 7 * L.s:
            return None
    cells = _cells({"grey": grey}, lab, ps, L.s, D)
    # first the gem count's own digits: they're drawn the same way every time, so a right one is within 0.02
    # and the nearest wrong one over 0.10. (The shared digits below took every 8 for a 0 and only just told
    # a 9, so until Dec 18 any count with an 8 or a 9 in it went unread.)
    v = _gem_exact(cells, D)
    if v is not None:
        return v
    # otherwise, e.g. at another window size: a little looser, but every digit must clearly beat its runner-up. On Dec 17 the
    # 6 in "4630" matched at 0.220 (0 next at 0.273) and gems went unread; adding that 6 as a template
    # made the 0 read as 6, so this is a per-reader rule instead.
    out = ""
    for c in cells:
        d, e, e2 = _best_digit2(c, D)
        if e > GEM_MAX_ERR or e2 < e * GEM_MARGIN:
            return None
        out += d
    return int(out) if out.isdigit() else None

