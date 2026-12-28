"""Saving to the cloud (Nav.upload) on a pretend Cloud menu made of saved pictures: Upload, then once more while it's orange,
never when a play time is unclear or the cloud's save has been played longer. python tests/test_upload.py <picture folder>"""
import os, sys, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICS = sys.argv[1]
sys.argv = [sys.argv[0], "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import event_collector as ec, menus, navigate, readers, steps      # noqa: E402

steps.record = steps.picture = lambda *a, **k: None
load = lambda n: cv2.imread(os.path.join(PICS, n + ".png"))      # noqa: E731
P = {n: load(n) for n in ("home", "cloud", "cloud@asking", "cloud@uploaded", "cloud@auto_off", "cloud@auto_on")}
L = ec.Layout(ec._find_mauve(P["cloud"]))
T = lambda d, h, m, s: ((d * 24 + h) * 60 + m) * 60 + s      # noqa: E731
for z in (1, .677, .6):                                                     # as taken, over Parsec, smaller still
    for n, cloud, local in (("cloud", T(25, 18, 58, 19), T(25, 19, 5, 50)), ("cloud@asking", T(25, 18, 58, 19), T(25, 19, 7, 49)),
                            ("cloud@uploaded", T(25, 19, 7, 52), T(25, 19, 8, 3)), ("cloud@auto_on", T(25, 19, 7, 52), T(25, 19, 14, 32))):
        x, y, s = ec._find_mauve(P[n])
        im = cv2.resize(P[n], None, fx=z, fy=z, interpolation=cv2.INTER_AREA) if z != 1 else P[n]
        assert (readers.played(im, ec.Layout((x * z, y * z, s * z)), "cloud"), readers.played(im, ec.Layout((x * z, y * z, s * z)), "local")) == (cloud, local), (z, n)
assert readers.played(P["home"], L, "cloud") is None


class Menu:
    """The game: Upload turns orange, back to red after 2.5 s, and saves on the second tap."""

    def __init__(self, start="cloud", saves=True, deaf=False):
        self.start, self.saves, self.deaf, self.at, self.taps, self.t = start, saves, deaf, "home", [], 0

    def tap(self, x, y):
        b = min(("cloud", "cloud_upload", "menu_x"), key=lambda n: sum((p - q) ** 2 for p, q in zip(L.pt(*menus.BUTTONS[n][0]), (x, y))))
        assert max(abs(p - q) for p, q in zip(L.pt(*menus.BUTTONS[b][0]), (x, y))) <= 2, (x, y)
        assert (b == "cloud") == (self.at == "home"), (b, self.at)
        self.taps.append(b)
        if b == "menu_x":
            self.at = "home"
        elif b == "cloud":
            self.at = self.start
        elif self.deaf:
            pass
        elif self.at == "cloud@asking":
            self.at = "cloud@uploaded" if self.saves else "cloud@auto_off"
        else:
            self.at, self.t = "cloud@asking", time.perf_counter()

    def look(self, top, fn, boxes=None, **k):
        time.sleep(0.004)
        if self.at == "cloud@asking" and time.perf_counter() - self.t > 2.5:
            self.at = self.start
        return fn(P[self.at])


def go(stop=lambda: False, **k):
    g = Menu(**k)
    ec.look = g.look
    nav = navigate.Nav(g, None, L, stop)
    out = nav.upload()
    assert nav.home() and g.at == "home"
    return out, g.taps[1:-1]


out, taps = go()
assert out == ("done", T(25, 19, 7, 52), True) and taps == ["cloud_upload"] * 2, (out, taps)
out, taps = go(start="cloud@auto_off")
assert out[0] == "done" and out[2] is False, out                             # auto-save is off: said, and left alone

real = readers.played                                                        # what must never be uploaded
readers.played = lambda im, L, w: T(0, 0, 9, 0) if w == "local" else real(im, L, w)
out, taps = go()
assert out[0] == "older" and not taps, (out, taps)                           # a fresh save
readers.played = lambda im, L, w: None if w == "local" else real(im, L, w)
out, taps = go()
assert out[0] == "unread" and not taps, (out, taps)
readers.played = lambda im, L, w: None if w == "cloud" else real(im, L, w)
out, taps = go()
assert out[0] == "unread" and not taps, (out, taps)
readers.played = real

out, taps = go(deaf=True)
assert out[0] == "closed" and taps == ["cloud_upload"], (out, taps)          # one tap, nothing happened: no second
t0, clock = time.time(), time.perf_counter
navigate.time = type("T", (), {"perf_counter": staticmethod(lambda: clock() * 4), "sleep": staticmethod(time.sleep)})      # (15 s in 4)
navigate.Nav.ORANGE = 0.8 * 4
out, taps = go(saves=False)
assert out[0] == "unsure" and taps == ["cloud_upload"] * 2, (out, taps)      # never a third
navigate.time = time
navigate.Nav.ORANGE = 0.8

n = [0]


def later():
    n[0] += 1
    return n[0] > 30


try:
    go(stop=later)
    raise AssertionError("went on")
except navigate.Stop:
    pass
print("upload: all fine")
