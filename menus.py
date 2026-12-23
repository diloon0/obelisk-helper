"""Where things are in the game's menus, and which screen is showing.

Screens are recognised the way rainbow floors are (rainbow_fp.py): a fingerprint of a few pixels whose
place and colour together belong to one screen only. Buttons aren't searched for: their spots are
remembered, and a small fingerprint of the button itself must match right there before it's tapped.
The fingerprints are in menus_fp.json, made from saved pictures by tools_fingerprints.py.
All places are in the reference layout (event_collector.Layout).
"""
import json, os
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOL = 30              # colour tolerance per channel, as in rainbow_fp
SURE = 0.9            # share of the pixels that must match
LOOSER = {"home": 0.7,  # things drift across the main menu for a moment, and no other screen matches it at all
          "mine": 0.5}  # the floor buttons: one of the arrows may look different on a world's first or last floor
PAD = 4               # reference px around the points to copy from the screen


class Print:
    """One fingerprint: pixels and their colours."""

    def __init__(self, pts, sure=SURE):
        a = np.array(pts, float)
        self.sure = sure
        self.xy, self.col = a[:, :2], a[:, 2:].astype(np.int16)
        self._for = None

    def at(self, L):
        key = (L.x0, L.y0, L.s)
        if self._for != key:                       # worked out once per window layout
            p = np.array([L.pt(x, y) for x, y in self.xy], int)
            m = int(PAD * L.s)
            self._for = key
            self.xs, self.ys = p[:, 0], p[:, 1]
            self.box = (p[:, 0].min() - m, p[:, 1].min() - m, p[:, 0].max() + m, p[:, 1].max() + m)
        return self

    def score(self, img, L):
        self.at(L)
        h, w = img.shape[:2]
        if self.xs.max() >= w or self.ys.max() >= h or self.xs.min() < 0 or self.ys.min() < 0:
            return 0.0
        return float((np.abs(img[self.ys, self.xs].astype(np.int16) - self.col).max(-1) <= TOL).mean())

    def ok(self, img, L):
        return self.score(img, L) >= self.sure


def load(path=os.path.join(HERE, "menus_fp.json")):
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    return ({k: Print(v, LOOSER.get(k, SURE)) for k, v in d["screens"].items()},
            {k: (tuple(v["tap"]), Print(v["pts"])) for k, v in d["buttons"].items()})


SCREENS, BUTTONS = load() if os.path.exists(os.path.join(HERE, "menus_fp.json")) else ({}, {})


def showing(img, L, names=None):
    """The name of the screen showing (of `names`, or of all), or None."""
    best = max(((SCREENS[n].score(img, L), n) for n in names or SCREENS), default=(0, None))
    return best[1] if best[1] and best[0] >= SCREENS[best[1]].sure else None


def button(img, L, name):
    """Where to tap button `name` (capture px) if it's there right now, else None."""
    tap, fp = BUTTONS[name]
    return L.pt(*tap) if fp.ok(img, L) else None
