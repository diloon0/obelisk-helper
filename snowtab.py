"""Reads snowflake upgrade levels from the event's Snowflakes tab.

The tab is a scrolling list of rows; each row has an upper box "level/max" and a lower
box with the effect ("+36%", "6x", "-"). The first rows are, in order:
  Auto Catch /25, Snowfall Rate /20, Golden Snowflakes /15, Golden Multiplier /10,
  Rainbow Snowflakes /10, Rainbow Multiplier /15, Snowball /1, Bonus Snowfall /1
Rows are identified by lining up the maxes we can see with that known order.
"""
import numpy as np
import cv2
import stats

COLUMN = (1328, 1416)                   # reference-layout x range of the level boxes
LIST_Y = (150, 930)                     # visible part of the list (above the bottom tab bar)
NORMAL_PATTERN = [25, 20, 15, 10, 10, 15, 1, 1]
PATTERN = [25, 20, 25, 20, 20, 20, 1, 1]       # corruption mode: the level caps of the Snowflakes list's rows
PLANNER_INDEX = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 7: 6}   # pattern row -> planner track
SNOW_TAB = (1376, 950)                  # bottom tab buttons
FIGHT_TAB = (1058, 950)
FIGHT_BTN = (1030, 925, 1088, 995)      # Fight icon + label, reference layout (template is at this size)
_fight_tpl = None


def fight_button_seen(img, L, thresh=0.8):
    """True if the (unselected) Fight tab button is where we'd tap it - i.e. the event's tab bar
    is really on screen and not covered by a menu or a different game screen."""
    global _fight_tpl
    if _fight_tpl is None:
        import os
        _fight_tpl = cv2.imread(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                             "templates", "fight_tab.png"))
        if _fight_tpl is None:
            return False
    tpl = cv2.resize(_fight_tpl, None, fx=L.s, fy=L.s, interpolation=cv2.INTER_LINEAR)
    m = 10                                                     # a little search margin (reference px)
    x0, y0, x1, y1 = L.box((FIGHT_BTN[0] - m, FIGHT_BTN[1] - m, FIGHT_BTN[2] + m, FIGHT_BTN[3] + m))
    area = img[max(y0, 0):y1, max(x0, 0):x1]
    if area.shape[0] < tpl.shape[0] or area.shape[1] < tpl.shape[1]:
        return False
    return float(cv2.matchTemplate(area, tpl, cv2.TM_CCOEFF_NORMED).max()) >= thresh


def _lines(img, L):
    """Reference-y centres of text lines inside the level-box column."""
    x0, y0, x1, y1 = L.box((COLUMN[0], LIST_Y[0], COLUMN[1], LIST_Y[1]))
    reg = img[y0:y1, x0:x1]
    hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)
    m = (hsv[..., 2] > 150) & (hsv[..., 1] < 80)
    rows = m.sum(axis=1)
    out, start = [], None
    for y, c in enumerate(list(rows) + [0]):
        if c > 2 and start is None:
            start = y
        elif c <= 2 and start is not None:
            if 8 * L.s <= y - start <= 16 * L.s:
                out.append((y0 + (start + y) / 2 - L.y0) / L.s + 63)
            start = None
    return out


def _read_line(img, L, yc, G):
    runs = stats._row_runs(img, L, yc, COLUMN, flake_check=True)
    if not runs or len(runs) != 1:
        return None
    s, worst = "", 0.0
    for c in runs[0]:
        ch, e = G.classify(c)
        s += ch; worst = max(worst, e)
    return s if worst <= stats.MAX_ERR else None


def read_boxes(img, L, G):
    G = G if isinstance(G, BoxGlyphs) else BoxGlyphs(G)
    """-> [(y, level, max)] for the upper 'level/max' box of each visible row, top to bottom.
    A row's two boxes are ~33 reference px apart; rows are ~85 apart."""
    lines = _lines(img, L)
    out = []
    for i, y in enumerate(lines):
        # the lower box sits ~33 px under its row's upper box; anything else is an upper box
        # (a lower box can be too small to see at all, e.g. a lone "-")
        if i > 0 and 26 <= y - lines[i - 1] <= 40:
            continue
        s = _read_line(img, L, y, G)
        if s and "/" in s:
            a, _, b = s.partition("/")
            if a.isdigit() and b.isdigit() and int(a) <= int(b):
                out.append((y, int(a), int(b)))
    return out


def align(boxes):
    """Match visible rows to PATTERN. -> {pattern index: level} or None if not unique."""
    maxes = [b for _, _, b in boxes]
    fits = []
    for off in range(-len(maxes) + 1, len(PATTERN)):
        overlap = [(i, off + i) for i in range(len(maxes)) if 0 <= off + i < len(PATTERN)]
        if len(overlap) >= 3 and all(maxes[i] == PATTERN[j] for i, j in overlap):
            # rows after the pattern must exist too (they're the regular Upgrades); before it, nothing
            if off + 0 >= 0 or True:
                fits.append(off)
    # the list starts at row 0, so a valid offset puts the first visible box at index >= 0
    fits = [f for f in fits if f >= 0]
    if len(fits) != 1:
        return None
    off = fits[0]
    return {off + i: boxes[i][1] for i in range(len(boxes)) if off + i < len(PATTERN)}


# ---------------------------------------------------------------- box digit examples
# The level boxes render digits at slightly different sub-pixel offsets as the list scrolls,
# so they get their own labelled examples (templates/snowtab/), on top of the general set.
import os
TDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "snowtab")
SYM = {"/": "slash"}


class BoxGlyphs:
    def __init__(self, base):
        self.flat = dict(base.flat)
        if os.path.isdir(TDIR):
            for f in os.listdir(TDIR):
                if f.endswith(".npy"):
                    ch = {v: k for k, v in SYM.items()}.get(f[:-4], f[:-4])
                    arr = np.load(os.path.join(TDIR, f))
                    self.flat[ch] = np.concatenate([self.flat[ch], arr]) if ch in self.flat else arr

    def classify(self, cell):
        return min(((ch, float(np.abs(cell - t).mean(axis=(1, 2)).min())) for ch, t in self.flat.items()),
                   key=lambda z: z[1])


def upper_lines(img, L):
    lines = _lines(img, L)
    return [y for i, y in enumerate(lines) if not (i > 0 and 26 <= y - lines[i - 1] <= 40)]


def learn(samples, truth_seq, G):
    """samples: [(img, L)]; truth_seq: the true 'level/max' texts of all rows, top to bottom.
    Each frame's visible upper boxes are lined up with truth_seq where the reads agree best."""
    import collections
    acc = collections.defaultdict(list)
    for img, L in samples:
        ys = upper_lines(img, L)
        reads = [_read_line(img, L, y, G) or "" for y in ys]
        best = None
        for off in range(-len(ys) + 1, len(truth_seq)):
            score = sum(sum(a == b for a, b in zip(r, truth_seq[off + i])) for i, r in enumerate(reads)
                        if 0 <= off + i < len(truth_seq))
            if best is None or score > best[0]:
                best = (score, off)
        off = best[1]
        for i, y in enumerate(ys):
            if not 0 <= off + i < len(truth_seq):
                continue
            runs = stats._row_runs(img, L, y, COLUMN, flake_check=True)
            if not runs or len(runs) != 1 or len(runs[0]) != len(truth_seq[off + i]):
                continue
            for c, ch in zip(runs[0], truth_seq[off + i]):
                acc[ch].append(c)
    os.makedirs(TDIR, exist_ok=True)
    for ch, lst in acc.items():
        np.save(os.path.join(TDIR, SYM.get(ch, ch) + ".npy"), np.stack(lst))
    return {ch: len(v) for ch, v in sorted(acc.items())}
