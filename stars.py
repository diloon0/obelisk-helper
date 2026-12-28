"""Drifting ("shooting") stars on the base mining screen (left half of the game window).

A star is a lemon-gold five-point star with a dark outline and a coloured symbol in the middle
(23 kinds, each its own colour: red Aries, green Taurus, ...). It spins while it drifts across the
mining area, trailing a few small yellow sparkles, and is lost once it leaves the screen. One tap
catches it (it vanishes). Spinning is why there's no picture template here: the test only uses
things a rotation can't change - how much lemon gold there is, how much dark coloured symbol
there is inside it (any colour), and that the symbol sits in the middle.

Why lemon gold (hue 23-36) and not just "pale gold": the golden-clouds biome is pale gold all over,
but orange-gold (hue 11-22); measured Dec 15 on a cloud floor the lemon mask stays clean there while
still covering the star. What else is lemon gold, and why it doesn't count (L.s 1.47):
  - the potion bar and nuggets at the left edge, a drone, the yellow bands of rainbow-floor stars and
    a bomb icon in the bomb panel: either too little lemon gold, no dark symbol in the middle, or
    they don't move - StarTracker.ready() only lets a track be tapped once it has drifted steadily
    for a few readings, which nothing but a star does
  - a star has about 720-1,900 lemon-gold pixels (bbox incl. trail 55-170 px) and 330-1,300 symbol px

find_stars() reads one frame. StarTracker joins readings from frame to frame into tracks, so
each star's speed is known and where it will be a moment later can be predicted
(a tap takes a little while to arrive, and the star keeps moving)."""
import math

import cv2
import numpy as np

MINE = (165, 160, 835, 980)        # reference coords of the base mining area

# Parts of the mining area covered by the game's own buttons and panels. A star drifting over
# one of these is still found (and tracked), but StarTracker.tap_point() never aims inside them.
NO_TAP = [(160, 155, 235, 630),     # left column: chest and potion bars, gift box, zodiac panel
          (234, 675, 695, 1010),    # bomb panel (with the card and bomb button left of it)
          (728, 158, 840, 218),     # resource counters, top right
          (783, 372, 840, 805),     # right column: up/down/auto buttons, event button
          (715, 780, 840, 985)]     # bottom right: the pot and the backpack
NO_TAP_MARGIN = 20                  # reference px a tap keeps clear of those (stars cross them often)

REF_S = 1.4698                     # pixel counts below were measured at this scale


def find_stars(img, L):
    """-> list of (x, y, size) in capture pixels, one per star seen in this frame."""
    x0, y0, x1, y1 = L.box(MINE)
    f = img[y0:y1, x0:x1]
    if f.size == 0:
        return []
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
    lemon = cv2.inRange(hsv, (23, 70, 215), (36, 200, 255)) & 1
    # the symbol: dark and coloured, any hue except the star's own gold/brown outline
    sym = cv2.inRange(hsv, (0, 90, 40), (11, 255, 170)) | cv2.inRange(hsv, (41, 90, 40), (180, 255, 170))
    # Capricorn's is slate grey (HSV 106,54,156), and so big that it cuts the lemon gold into separate arms, each too
    # small to count: most of its stars were overlooked (Dec 28). So where there's slate, look again with it joining them.
    slate = cv2.inRange(hsv, (100, 40, 90), (125, 89, 175)) & 1
    sym = (sym & 1) | slate
    k = L.s / REF_S
    out = _stars_in(lemon, lemon, sym, k, x0, y0)
    if cv2.countNonZero(slate) >= 150 * k * k:
        for x, y, size in _stars_in(lemon | slate, lemon, sym, k, x0, y0):
            if all(math.hypot(x - a, y - b) > 40 * k for a, b, _ in out):
                out.append((x, y, size))
    return out


def _stars_in(joined, lemon, sym, k, x0, y0):
    """The stars among the connected pieces of `joined`."""
    k2 = k * k
    m = cv2.dilate(joined, np.ones((9, 9), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(m, 8)
    out = []
    for i in range(1, n):
        bx, by, bw, bh, _ = st[i]
        if not (45 * k <= bw <= 170 * k and 45 * k <= bh <= 170 * k):
            continue
        reg = lab[by:by + bh, bx:bx + bw] == i
        if int(lemon[by:by + bh, bx:bx + bw][reg].sum()) < 700 * k2:
            continue
        ss = sym[by:by + bh, bx:bx + bw] & reg
        if int(ss.sum()) < 250 * k2:
            continue
        # the symbol sits in the middle of the star
        ys, xs = np.nonzero(ss)
        if math.hypot(xs.mean() - bw / 2, ys.mean() - bh / 2) > 0.3 * max(bw, bh):
            continue
        # the star's centre is the symbol's centre (the lemon blob also takes in the trail)
        out.append((int(xs.mean()) + bx + x0, int(ys.mean()) + by + y0, int(max(bw, bh))))
    return out


class StarTracker:
    """Joins find_stars() readings over time. Each track: points [(t, x, y)], last seen time."""
    MATCH = 90          # reference px a star may move between two readings and stay the same track
    LOST = 1.0          # seconds unseen before a track is dropped

    def __init__(self):
        self.tracks = []
        self._next = 1

    def update(self, t, found, L):
        """Feed one frame's find_stars() result (taken at time t). -> the live tracks."""
        free = list(found)
        for tr in self.tracks:
            if not free:
                break
            px, py = self.predict(tr, t)
            j = min(range(len(free)), key=lambda j: math.hypot(free[j][0] - px, free[j][1] - py))
            if math.hypot(free[j][0] - px, free[j][1] - py) <= self.MATCH * L.s:
                x, y, _ = free.pop(j)
                tr["pts"].append((t, x, y))
                tr["pts"] = tr["pts"][-8:]
                tr["seen"] = t
        for x, y, _ in free:
            self.tracks.append({"id": self._next, "pts": [(t, x, y)], "seen": t, "born": t})
            self._next += 1
        self.tracks = [tr for tr in self.tracks if t - tr["seen"] <= self.LOST]
        return self.tracks

    @staticmethod
    def velocity(tr):
        """(vx, vy) in px/s from a straight-line fit of the recent points (0, 0 if too few)."""
        p = tr["pts"]
        if len(p) < 2 or p[-1][0] - p[0][0] < 0.1:
            return 0.0, 0.0
        ts = np.array([q[0] for q in p])
        ts -= ts.mean()
        d = float((ts * ts).sum())
        return (float((ts * np.array([q[1] for q in p])).sum() / d),
                float((ts * np.array([q[2] for q in p])).sum() / d))

    MIN_SPEED = 25      # reference px/s: slower than this is not a drifting star (stars do ~40-60)

    def ready(self, tr, L):
        """True once this track looks like a drifting star: seen at least 3 times over 0.3 s or
        more, moving steadily (a static or flickering false sighting never gets here)."""
        p = tr["pts"]
        if len(p) < 3 or p[-1][0] - p[0][0] < 0.3:
            return False
        vx, vy = self.velocity(tr)
        if math.hypot(vx, vy) < self.MIN_SPEED * L.s:
            return False
        # straight line: no reading more than ~25 ref px off the fitted path
        t0, x0, y0 = p[-1]
        return all(math.hypot(x - (x0 + vx * (t - t0)), y - (y0 + vy * (t - t0))) <= 25 * L.s
                   for t, x, y in p)

    def predict(self, tr, t):
        t0, x, y = tr["pts"][-1]
        vx, vy = self.velocity(tr)
        return x + vx * (t - t0), y + vy * (t - t0)

    def tap_point(self, tr, t, L, lead=0.15):
        """Where to tap this star so the tap lands on it about `lead` seconds from t,
        or None if that spot is outside the mining area or on one of the game's panels/buttons."""
        x, y = self.predict(tr, t + lead)
        mx0, my0, mx1, my1 = L.box(MINE)
        if not (mx0 + 10 <= x <= mx1 - 10 and my0 + 10 <= y <= my1 - 10):
            return None
        g = NO_TAP_MARGIN
        for b in NO_TAP:
            a0, b0, a1, b1 = L.box((b[0] - g, b[1] - g, b[2] + g, b[3] + g))
            if a0 <= x <= a1 and b0 <= y <= b1:
                return None
        return int(x), int(y)


# Super stars (1 in ~100 stars; one tap catches one): a big icy-blue five-point star, a pale fill
# (BGR ~246,223,173 = hue 99, sat 76) inside a darker blue outline, with small blue sparkles.
# Measured Dec 15 on 31 pictures of 3 super stars (L.s 1.47): the pale fill is one blob of
# 5,300-5,500 px in a ~112x112 box with a star's solidity of 0.60-0.62, whichever way it spins.
# The cloud floor's pale sky is one huge blob; blue rocks and rainbow-floor stars are saturated.
SUPER_FILL = ((93, 50, 228), (106, 105, 255))


def find_super_stars(img, L):
    """-> list of (x, y, size) in capture pixels, one per super star seen in this frame."""
    x0, y0, x1, y1 = L.box(MINE)
    f = img[y0:y1:2, x0:x1:2]                   # half size: the star is still ~56 px across
    if f.size == 0:
        return []
    m = cv2.inRange(cv2.cvtColor(f, cv2.COLOR_BGR2HSV), *SUPER_FILL)
    k = L.s / REF_S
    n, lab, st, cen = cv2.connectedComponentsWithStats(m, 8)
    out = []
    for i in range(1, n):
        bx, by, bw, bh, a = st[i]
        if not (950 * k * k <= a <= 1800 * k * k and 44 * k <= bw <= 70 * k and 44 * k <= bh <= 70 * k):
            continue
        pts = cv2.findNonZero((lab[by:by + bh, bx:bx + bw] == i).astype(np.uint8))
        solid = a / max(1.0, cv2.contourArea(cv2.convexHull(pts)))
        if not 0.5 <= solid <= 0.74:
            continue
        out.append((int(cen[i][0] * 2) + x0, int(cen[i][1] * 2) + y0, int(max(bw, bh) * 2)))
    return out
