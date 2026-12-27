"""A window left open is seen and closed: also the Resources window and the floor list, which leave the main menu and
the floor arrows in view. Uses saved pictures instead of the game.   python tests/test_left_open.py <picture folder>"""
import glob, os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICS = sys.argv[1]
sys.argv = [sys.argv[0], "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import app, chores, event_collector as ec, menus, navigate, steps      # noqa: E402

rows = []
steps.record, steps.picture = lambda *a, **k: rows.append(a), lambda *a, **k: None
REF = (369, 45, 2.041994750656168)
E = app.Engine


class Eng:
    FLOOR_BTN_AREA, mine_showing, at_mine, any_x, back_to_mine = E.FLOOR_BTN_AREA, E.mine_showing, E.at_mine, E.any_x, E.back_to_mine

    def __init__(self):
        self.clicks, self.ptr = type("C", (), {"touching": lambda s: False})(), self
        self.taps = []

    def release(self):
        pass

    def tap(self, x, y):
        self.taps.append((x, y))
        self.im = self.after

    def _frame_keep(self, top, L):
        return self.im, L


bad, n, seen = [], 0, {}
load = lambda f: (lambda im: (im, ec.Layout(ec._find_mauve(im) or REF)))(cv2.imread(f))      # noqa: E731
files = {os.path.basename(f)[:-4]: f for f in glob.glob(os.path.join(PICS, "*.png"))}
homes = {}
for k in ("home", "home@parsec1"):
    im, L = load(files[k])
    homes[im.shape] = im
app.time.sleep = navigate.time.sleep = lambda s: None
for name, f in sorted(files.items()):
    im, L = load(f)
    e, scr = Eng(), name.split("@")[0]
    window = scr.startswith(("floors", "resources"))
    seen[window] = seen.get(window, 0) + 1
    own = [b for b in ("resources_x", "floors_x") if menus.button(im, L, b)]
    if own and not window:
        bad.append((name, "has the X of a window that isn't open", own))
    if scr == "home" and "bomb" not in name and e.at_mine(im, L) != bool(e.mine_showing(im, L) and not chores.menu_x(im, L)
                                                                        and chores.stargazing_button(im, L)):
        bad.append((name, "the plain screen is judged differently than before"))
    if not window:
        continue
    if not own or e.at_mine(im, L):
        bad.append((name, "passes for the plain mining screen", own))
    if im.shape in homes:
        n += 1
        e.im, e.after = im, homes[im.shape]
        if not e.back_to_mine(None, L) or len(e.taps) != 1:
            bad.append((name, "wasn't closed", e.taps))
        # one wrong look ("home") right before closing: it's closed all the same
        e = Eng(); e.im, e.after = im, homes[im.shape]
        looks = [homes[im.shape]]
        ec.look = lambda top, fn, boxes=None, **k: fn(looks.pop() if looks else e.im)
        del rows[:]
        if not navigate.Nav(e, None, L).home() or len(e.taps) != 1 or rows[0][1] != "home after all?":
            bad.append((name, "one wrong look and it stays open", e.taps, rows))
        if not navigate.Nav(e, None, L).home() or len(e.taps) != 1:
            bad.append((name, "tapped on the plain screen", e.taps))
for b in bad:
    print("FAILED", b)
print(f"{seen} pictures, {n} closed: " + ("all right" if not bad else f"{len(bad)} wrong"))
sys.exit(bool(bad or not n))
