"""Reads the event playfield's HUD: current wave, best wave, and player health.

Text is the game's pixel font drawn without the resource bar's mauve backdrop,
so pieces are found by brightness. Digits are classified by nearest neighbour
against labelled HUD examples stored in templates/hud/.
"""
import os
import numpy as np
import cv2
import resource_bar as rb

HERE = os.path.dirname(os.path.abspath(__file__))
TDIR = os.path.join(HERE, "templates", "hud")
WAVE_BOX = (1230, 307, 1480, 336)      # "Wave:N [Boss]   Best Wave:M"   (reference layout; moved down 45
                                       # in the Dec 9 update, when the Seasonal bar moved above the playfield)
HEALTH_BOX = (1066, 228, 1262, 254)    # "Health cur/max" inside the player's green bar
BAR_ROW = (1076, 232, 1257, 233)       # a thin strip of the health bar above the text
MAX_ERR = 0.22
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
          # (h >= 1: since the Dec 9 update the wave line sits half a pixel lower, and the colon's top dot
          # can come out one pixel tall)
          for i in range(1, n) if st[i][4] >= 3 and st[i][3] >= 1 and st[i][2] < 40 * L.s]
    return sorted(ps, key=lambda p: p["x"]), grey, lab


def _classify(cells, D, strict=False):
    """strict: a digit that only narrowly beats another one makes the read fail (as on the resource
    bar) - on Dec 16 a max health of 4630 was sometimes read as 4030 late in a run."""
    out, worst = [], 0.0
    for c in cells:
        if not D.digits:
            return None, 1.0
        d, e, e2 = rb._best_digit2(c, D)
        if strict and e > rb.CLEAR_ERR and e2 < e * rb.CLEAR_MARGIN:
            return None, 1.0
        out.append(d); worst = max(worst, e)
    return "".join(out), worst


def _digit_run(ps, start_x, s):
    """Pieces right of start_x, taken left-to-right until a word gap."""
    run = []
    for p in ps:
        if p["x"] <= start_x:
            continue
        if run and p["x"] - (run[-1]["x"] + run[-1]["w"]) > 7 * s:
            break
        run.append(p)
    return run


def _wave_runs(img, L):
    r = _pieces(img, L, WAVE_BOX)
    if not r:
        return None
    ps, grey, lab = r
    tall = [p for p in ps if p["h"] >= 8 * L.s]
    if not tall:
        return None
    # keep only the main text line (a boss's health tag can sit just below it):
    # every character on the line shares the same bottom edge
    base = float(np.median([p["y"] + p["h"] for p in tall]))
    tall = [p for p in tall if abs(p["y"] + p["h"] - base) <= 2 * L.s]
    dots = [p for p in ps if p["h"] <= 3 * L.s and p["w"] <= 3 * L.s
            and base - 14 * L.s <= p["y"] <= base + 1 * L.s]
    # colons are a pair of dots stacked at the same x
    # (since the Dec 9 update a colon's top dot can be too faint to find, so a lone dot sitting on
    # the baseline counts too - the wave line has no other dots)
    colons = sorted({round(d["x"] / (3 * L.s)) for d in dots
                     if sum(abs(e["x"] - d["x"]) <= 2 * L.s for e in dots) >= 2
                     or abs(d["y"] + d["h"] - base) <= 2 * L.s})
    colons = [c * 3 * L.s for c in colons]
    xs = []
    for c in colons:                      # merge near-duplicates
        if not xs or c - xs[-1] > 6 * L.s:
            xs.append(c)
    if len(xs) != 2:                      # a snowflake's specks can look like extra colons
        return None
    wave = _digit_run(tall, xs[0] + 1 * L.s, L.s)
    best = _digit_run(tall, xs[1] + 1 * L.s, L.s)
    if not wave or not best:
        return None
    # Snowflakes drift over this line (since the Dec 9 update it sits inside the flake area): a
    # flake over a digit makes it vanish, so "45" read as "4" or "31" as "1" - a run was logged as
    # ending on wave 4. The line is right-aligned, so the gap between its two colons is fixed by
    # the wave's digit count and whether " Boss" follows it (measured at L.s 1.47: 197 px for one
    # digit, +14.2 per extra character, " Boss" = 5 characters). Reads that don't fit are dropped.
    k = L.s / 1.4698
    if wave[0]["x"] - xs[0] > 20 * k or best[0]["x"] - xs[1] > 20 * k:
        return None                       # the first digit is hidden
    extra = round((xs[1] - xs[0] - 197 * k) / (14.2 * k))
    want = extra + 1 if extra < 5 else extra - 4
    if len(wave) != want:
        return None
    if max(p["x"] + p["w"] for p in tall) - (best[-1]["x"] + best[-1]["w"]) > 3 * k:
        return None                       # the best wave's last digit is hidden
    global last_boss
    last_boss = extra >= 5
    return grey, lab, wave, best


last_boss = False                         # whether the last good wave read said "Boss"


def _health_runs(img, L):
    r = _pieces(img, L, HEALTH_BOX)
    if not r:
        return None
    ps, grey, lab = r
    ps = [p for p in ps if p["h"] >= 6 * L.s]
    if len(ps) < 4:
        return None
    med = float(np.median([p["h"] for p in ps]))
    slash = [p for p in ps if p["h"] >= 1.25 * med]
    if len(slash) != 1:
        return None
    sl = slash[0]
    right = [p for p in ps if p["x"] > sl["x"] + sl["w"] - 1]
    left = []
    for p in reversed([p for p in ps if p["x"] + p["w"] <= sl["x"] + 1]):
        edge = (left[-1]["x"] if left else sl["x"])
        if edge - (p["x"] + p["w"]) > 7 * L.s:
            break
        left.append(p)
    left.reverse()
    if not left or not right:
        return None
    return grey, lab, left, right


def bar_fill(img, L):
    """Fraction of the player's health bar that is green (0..1), or None."""
    x0, y0, x1, y1 = L.box(BAR_ROW)
    strip = img[y0:y1 + 1, x0:x1]
    if strip.size == 0:
        return None
    b, g, r = strip[..., 0].astype(int), strip[..., 1].astype(int), strip[..., 2].astype(int)
    green = ((g > 100) & (g > r + 50) & (g > b + 50)).mean(axis=0) > 0.5
    return float(green.mean())


def read_wave(img, L, D, expect=(), expect_best=()):
    """-> (wave, best_wave) or None. expect / expect_best: the values the run tracker expects (this
    wave or the next; the last best). A number refused only as a close call is taken when its plain
    best guess is exactly one of those - in "101".."109" the 1's foot touches the 0, so the 0 is cut
    off-centre and every frame was a close call (Dec 16: waves 101-109, 201-209, 301-309 unread)."""
    r = _wave_runs(img, L)
    if not r:
        return None
    grey, lab, wave, best = r
    m = {"grey": grey}

    def num(run, ok):
        cells = rb._cells(m, lab, run, L.s, D)
        v, e = _classify(cells, D, strict=True)
        if not v and ok:
            v2, e2 = _classify(cells, D)
            if v2 and v2.isdigit() and int(v2) in ok:
                return v2, e2
        return v, e
    w, e1 = num(wave, expect)
    b, e2 = num(best, expect_best)
    if not w or not b or max(e1, e2) > MAX_ERR:
        return None
    return int(w), int(b)


def read_health(img, L, D):
    """-> (current, maximum) or None. Cross-checked against the bar's fill."""
    r = _health_runs(img, L)
    if not r:
        return None
    grey, lab, left, right = r
    m = {"grey": grey}
    c, e1 = _classify(rb._cells(m, lab, left, L.s, D), D, strict=True)
    mx, e2 = _classify(rb._cells(m, lab, right, L.s, D), D, strict=True)
    if not c or not mx or max(e1, e2) > MAX_ERR:
        return None
    c, mx = int(c), int(mx)
    if mx == 0 or c > mx:
        return None
    f = bar_fill(img, L)
    if f is not None and abs(f - c / mx) > 0.08:
        return None
    return c, mx


def read_gems(img, L, D):
    """Your gem count from the game's top bar -> int or None."""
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
    cells = rb._cells({"grey": grey}, lab, ps, L.s, D)
    # first the gem count's own digits: they're drawn the same way every time, so a right one is within 0.02
    # and the nearest wrong one over 0.10. (The shared digits below took every 8 for a 0 and only just told
    # a 9, so until Dec 18 any count with an 8 or a 9 in it went unread.)
    v = _gem_exact(cells, D)
    if v is not None:
        return v
    # otherwise, e.g. at another window size: a little looser than MAX_ERR, but every digit must clearly beat its runner-up. On Dec 17 the
    # 6 in "4630" matched at 0.220 (0 next at 0.273) and gems went unread; adding that 6 as a template
    # made the 0 read as 6, so this is a per-reader rule instead.
    out = ""
    for c in cells:
        d, e, e2 = rb._best_digit2(c, D)
        if e > GEM_MAX_ERR or e2 < e * GEM_MARGIN:
            return None
        out += d
    return int(out) if out.isdigit() else None


def learn(samples):
    """samples: [(img, L, wave, best, cur, max)] with None for anything unreadable."""
    acc = {}

    def add(cells, value):
        if value is None or cells is None or len(cells) != len(str(value)):
            return False
        for c, ch in zip(cells, str(value)):
            if c is not None:
                acc.setdefault(ch, []).append(c)
        return True

    skipped = 0
    for img, L, wave, best, cur, mx in samples:
        wr = _wave_runs(img, L)
        if wr and wave is not None:
            grey, lab, wv, bs = wr
            skipped += not add(rb._cells({"grey": grey}, lab, wv, L.s), wave)
            skipped += not add(rb._cells({"grey": grey}, lab, bs, L.s), best)
        hr = _health_runs(img, L)
        if hr and cur is not None:
            grey, lab, lf, rt = hr
            skipped += not add(rb._cells({"grey": grey}, lab, lf, L.s), cur)
            skipped += not add(rb._cells({"grey": grey}, lab, rt, L.s), mx)
    os.makedirs(TDIR, exist_ok=True)
    for ch, lst in acc.items():
        np.save(os.path.join(TDIR, f"digit_{ch}.npy"), np.stack(lst))
    return sorted(acc), skipped
