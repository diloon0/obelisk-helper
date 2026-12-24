"""A menu the helper can't name (left open and scrolled down) gets closed by its X, and nothing else gets tapped.
Uses saved pictures instead of the game.   python tests/test_unknown_menu.py <picture folder>
Scrolled menus are named  unknown@<anything>.png  there; every other menu is made unknown by painting over its page."""
import glob, os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICS = sys.argv[1]
sys.argv = [sys.argv[0], "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import event_collector as ec, menus, navigate, steps      # noqa: E402

steps.record = steps.picture = lambda *a, **k: None
REF = (369, 45, 2.041994750656168)
load = lambda f: (lambda im: (im, ec.Layout(ec._find_mauve(im) or REF)))(cv2.imread(f))      # noqa: E731


class Game:
    """Shows one picture; tapping the X shows the mining screen (if `closes`). -> the taps are kept."""

    def __init__(self, im, L, home, closes=True):
        self.im, self.L, self.after, self.closes, self.taps = im, L, home, closes, []

    def tap(self, x, y):
        self.taps.append((x, y))
        if self.closes:
            self.im = self.after


bad, n = [], 0
files = {os.path.basename(f)[:-4]: f for f in glob.glob(os.path.join(PICS, "*.png"))}
homes = {}
for f in ("home", "home@parsec1"):
    im, L = load(files[f])
    homes[im.shape] = im
for name, f in sorted(files.items()):
    im, L = load(f)
    if im.shape not in homes or name.startswith("mine"):
        continue
    scr = name.split("@")[0]
    over = scr.startswith(("floors", "resources", "home"))
    if scr != "unknown" and not over:                     # keep only the mine and the strip with the X
        x0, y0, x1, y1 = L.box((880, 140, 1700, 985))
        im = im.copy(); im[y0:y1, x0:x1] = (40, 40, 40)
        X = menus.BUTTONS["menu_x"][1].at(L).box
        keep = im[X[1]:X[3], X[0]:X[2]].copy()
        for k in menus.SCREENS:                           # whatever still gives its name away
            if menus.SCREENS[k].ok(im, L) and k not in ("mine",):
                a = menus.SCREENS[k].at(L).box
                im[a[1]:a[3], a[0]:a[2]] = (40, 40, 40)
        im[X[1]:X[3], X[0]:X[2]] = keep
    g = Game(im, L, homes[im.shape])
    ec.look = lambda top, fn, boxes=None, **k: fn(g.im)
    nav = navigate.Nav(g, None, L)
    n += 1
    if over:
        if scr == "home" and (not nav.home() or g.taps):
            bad.append((name, "tapped on the plain screen", g.taps))
        continue
    if nav.where(0) is not None:
        bad.append((name, "should be unknown here", nav.where(0)))
        continue
    want = tuple(map(int, L.pt(*menus.BUTTONS["menu_x"][0])))
    ok = nav.home()
    if not ok or nav.unknown or [tuple(map(int, t)) for t in g.taps] != [want]:
        bad.append((name, ok, nav.unknown, g.taps, want))
# no X in sight (a popup over it): nothing at all is tapped, and it says it doesn't know the screen
im, L = load(files["home"])
im = im // 3
g = Game(im, L, im)
ec.look = lambda top, fn, boxes=None, **k: fn(g.im)
nav = navigate.Nav(g, None, L)
if nav.home() or g.taps or not nav.unknown:
    bad.append(("dark popup", g.taps, nav.unknown))
print(n, "pictures", "ALL RIGHT" if not bad else "")
for b in bad:
    print("WRONG", b)
sys.exit(bool(bad))
