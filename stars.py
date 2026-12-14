"""Drifting stars on the base mining screen (left half of the game window).

A star is a pale gold five-point star with a dark-red zodiac symbol in the middle. It spins
while it drifts across the mining area, trailing a few small yellow sparkles, and is lost once
it leaves the screen. Spinning is why there's no picture template here: the test only uses
things a rotation can't change, namely how much pale gold there is, how much dark red there is
inside it, and that the red sits in the middle.

What else on that screen is yellow and red, and why it doesn't count (measured Dec 13, L.s 1.47):
  - the glowing cracks and gold nuggets are a much more saturated gold (S about 225, the star about 130)
  - the chest and potion icons, the ship, the bomb panel and the cards have at most about 1,050
    pale-gold pixels; a whole star has about 1,900-2,600, with 300-450 dark red inside it
  - the sparkle trail is small (about 32 px) and has hardly any red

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
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    pale = ((h >= 16) & (h <= 36) & (s >= 60) & (s <= 190) & (v >= 200)).astype(np.uint8)
    red = (((h <= 8) | (h >= 170)) & (s >= 120) & (v >= 90)).astype(np.uint8)
    k2 = (L.s / REF_S) ** 2
    m = cv2.dilate(pale, np.ones((7, 7), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(m, 8)
    out = []
    for i in range(1, n):
        bx, by, bw, bh, _ = st[i]
        if not (45 * L.s / REF_S <= bw <= 140 * L.s / REF_S and 45 * L.s / REF_S <= bh <= 140 * L.s / REF_S):
            continue
        reg = lab[by:by + bh, bx:bx + bw] == i
        n_pale = int(pale[by:by + bh, bx:bx + bw][reg].sum())
        rr = red[by:by + bh, bx:bx + bw] & reg
        n_red = int(rr.sum())
        if n_pale < 1100 * k2 or n_red < 180 * k2:
            continue
        # the red symbol sits in the middle of the star
        ys, xs = np.nonzero(rr)
        cx, cy = bx + bw / 2, by + bh / 2
        if math.hypot(xs.mean() + bx - cx, ys.mean() + by - cy) > 0.3 * max(bw, bh):
            continue
        # the star's centre is the red symbol's centre (the pale blob also takes in the trail)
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
