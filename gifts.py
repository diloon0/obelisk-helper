"""The gift boxes of the seasonal event's fight (Christmas 2026), worth having for the main game.

Items lie in 22 fixed spots along both sides of the playfield. A gift box is never replaced by another item
and no second one comes until it's collected, so all there is to do is look now and then and tap it once.
It's recognised like a rainbow floor: a few of its pixels, looked at only in those spots (tools_gifts.py).
"""
import numpy as np

COLUMNS, TOP, STEP, ROWS = (1142.4, 1396.2), 358.6, 50.83, 11      # reference px (event_collector.Layout)
BODY = (1.4, -3.4)                 # the box's middle, from its spot
TOL, SURE = 30, 0.8
NEAR = 1                           # it may be drawn a pixel off, depending on the window's size
SPOTS = np.array([(x, TOP + STEP * r) for x in COLUMNS for r in range(ROWS)])
# [x, y from the spot, blue, green, red]
PTS = np.array([
    [-7.3, -18.6, 66, 44, 140], [-4.4, -18.6, 66, 44, 140], [-2.9, -14.3, 66, 43, 139], [7.9, -12.1, 198, 158, 24],
    [8.7, -12.1, 198, 158, 24], [-8.0, -5.6, 74, 73, 214], [-7.3, -5.6, 74, 73, 214], [5.8, -5.6, 66, 44, 140],
    [6.5, -5.6, 66, 44, 140], [10.1, -6.3, 142, 83, 24], [-8.0, -2.7, 74, 73, 214], [5.8, -2.7, 66, 44, 140],
    [6.5, -2.7, 66, 44, 140], [-0.0, -1.9, 139, 80, 23], [0.7, -1.9, 140, 81, 24], [-7.3, 0.2, 74, 73, 215],
    [-7.3, 0.9, 74, 73, 215], [5.8, 2.4, 66, 44, 140], [-0.0, 3.1, 140, 81, 24], [0.7, 3.1, 140, 81, 24],
    [10.1, 3.1, 142, 83, 24], [10.1, 3.8, 142, 83, 24], [5.0, 5.3, 66, 44, 140], [-7.3, 6.7, 66, 44, 141],
    [0.7, 8.2, 140, 81, 24], [1.4, 8.2, 140, 81, 24],
], float)


def scores(img, L):
    """How much of the gift box each spot shows (0 to 1)."""
    k = np.arange(-NEAR, NEAR + 1)
    p = SPOTS[:, None] + PTS[None, :, :2]                                            # spot, point
    x = np.rint(L.x0 + (p[..., 0] - 164) * L.s).astype(int)[..., None, None] + k[:, None]      # spot, point, dx, dy
    y = np.rint(L.y0 + (p[..., 1] - 63) * L.s).astype(int)[..., None, None] + k
    if x.min() < 0 or y.min() < 0 or x.max() >= img.shape[1] or y.max() >= img.shape[0]:
        return np.zeros(len(SPOTS))
    ok = np.abs(img[y, x].astype(np.int16) - PTS[None, :, None, None, 2:]).max(-1) <= TOL
    return ok.mean(1).max((1, 2))


def spot(img, L):
    """The spot (0-21) with a gift box, or None."""
    sc = scores(img, L)
    i = int(sc.argmax())
    return i if sc[i] >= SURE else None


def tap_at(i):
    """The middle of a box in spot `i` (reference px)."""
    return SPOTS[i][0] + BODY[0], SPOTS[i][1] + BODY[1]


AREA = (COLUMNS[0] - 20, TOP - 30, COLUMNS[1] + 20, TOP + STEP * (ROWS - 1) + 25)

FIELDS = ["time", "gifts", "watched_min", "collected_by"]          # data/gifts.csv


def total(rows):
    """'3 so far, about one every 1.5 hours of watching' from the rows of data/gifts.csv."""
    n, h = sum(int(r["gifts"]) for r in rows), sum(float(r["watched_min"]) for r in rows) / 60
    return f"{n} so far" + (f", about one every {h / n:.1f} hours of watching" if n and h >= 0.1 else "")


if __name__ == "__main__":             # python gifts.py: the total up to now
    import os
    import tracker
    print("Gift boxes:", total(tracker.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "gifts.csv"))))
