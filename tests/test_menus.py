"""Checks the menu fingerprints and number readers on saved pictures (hits/menu_pictures, this computer only).
Taps nothing and writes nothing.   python tests/test_menus.py [picture folder]"""
import glob, os, sys, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
PICS = ARGS[0] if ARGS else os.path.join(HERE, "hits", "menu_pictures")
SIZE = next((float(a[7:]) for a in sys.argv if a.startswith("--size=")), 1.0)     # e.g. 0.677: the screen over Parsec
sys.argv = [sys.argv[0], "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import numpy as np      # noqa: E402
import event_collector as ec, menus, readers, tools_cards, tools_glyphs      # noqa: E402

ims, bad = {}, []


def pic(name):
    if name not in ims:
        im = cv2.imread(os.path.join(PICS, name + ".png"))
        x, y, s = ec._find_mauve(im) or (tools_cards.CANVAS if "@c" in name else (369, 45, 2.041994750656168))
        if SIZE != 1:
            im = cv2.resize(im, None, fx=SIZE, fy=SIZE, interpolation=cv2.INTER_AREA)
        ims[name] = im, ec.Layout((x * SIZE, y * SIZE, s * SIZE))
    return ims[name]


def check(what, got, want):
    if got != want:
        bad.append(f"{what}: got {got}, expected {want}")


names = [os.path.basename(f)[:-4] for f in glob.glob(os.path.join(PICS, "*.png"))]
if not names:
    sys.exit("no pictures in " + PICS)
beside = [k for k in menus.SCREENS if k not in ("mine", "home")]
for n in names:
    s = n.split("@")[0]
    if s != "mine":
        check(n, menus.showing(*pic(n), beside), None if s in ("home", "unknown") else s)
        check(n + " home", menus.SCREENS["home"].ok(*pic(n)) and menus.SCREENS["mine"].ok(*pic(n)), s == "home")
wrong = 0
for p, box, t in tools_glyphs.fields():
    check(f"{p} number", readers.text(*pic(p), box), t)
for p in names:
    if p.startswith("home@bomb_"):
        check(p, readers.bomb_at(*pic(p), readers.BOMB_SHOWN), p[10:])
        check(p + " box", readers.bomb_at(*pic(p), readers.BOMB_AUTO), "veinmorpher")
        check(p + " grid", [k for k in readers.BOMB_NAMES if not readers.bomb_in_slot(*pic(p), k)], [])
check("autobomb off", [(readers.autobomb_on(*pic(p)), readers.cherry_saved(*pic(p)))
                       for p in ("home@auto_off", "home@cherry_red", "floors")], [(False, True), (False, False), (None, None)])
check("floor", readers.current_floor(*pic("floors"), 2), 46)
check("floor, other world", readers.current_floor(*pic("floors_w1"), 1), None)
check("stars", readers.star_floors(*pic("floors_w1"), 1),
      {"Libra": 4, "Sagittarius": 7, "Leo": 13, "Scorpio": 21, "Aries": 26, "Taurus": 36, "Virgo": 41})
check("stars, with Cancer and later ones", [readers.star_floors(*pic(p), w) for p, w in (("floors_w1@cancer", 1), ("floors@capricorn", 2))],
      [{"Cancer": 4, "Leo": 5, "Aries": 12, "Gemini": 18, "Sagittarius": 21, "Taurus": 27, "Aquarius": 34, "Libra": 39},
       {"Scorpio": 44, "Capricorn": 57, "Virgo": 58}])
check("the same after they moved", [readers.star_floors(*pic(p), w) for p, w in (("floors_w1@stars2030", 1), ("floors@stars2030", 2))],
      [{"Capricorn": 2, "Taurus": 9, "Aquarius": 12, "Virgo": 17, "Aries": 19, "Scorpio": 27, "Gemini": 29, "Cancer": 39, "Libra": 42},
       {"Leo": 43, "Sagittarius": 59}])
with np.load(readers.STAR_TILES) as z:      # (Dec 27: Cancer's symbol was missing, so it "was on a locked floor" for ever)
    check("every star's symbol is known", sorted([k for k in z.files if k[0] != "_"]), sorted(readers.STARS[1:]))
check("autobomb", (readers.autobomb_on(*pic("home")), readers.cherry_saved(*pic("home"))), (True, True))
check("auto complete", tuple(readers.auto_complete(*pic(p)) for p in ("contracts", "contracts@ticked", "craft", "home", "sell", "store", "upgrades", "cloud", "floors", "resources")),
      (False, True) + (None,) * 8)
seen = [f(*pic(p), w) for p, w in (("floors_w1@cancer39", 1), ("floors@63", 2)) for f in (readers.star_floors, readers.star_covered)]
check("Cancer on 39 (Dec 28: overlooked), and the update notice over 25 and 27", seen,
      [{"Capricorn": 2, "Taurus": 9, "Aquarius": 12, "Virgo": 17, "Aries": 19, "Gemini": 29, "Cancer": 39, "Libra": 42}, [25, 27], {"Leo": 43, "Sagittarius": 59}, []])
check("nothing covered", [readers.star_covered(*pic(p), 1) for p in ("floors_w1", "floors_w1@cancer", "floors_w1@stars1628", "floors_w1@stars2030")], [[]] * 4)
for p in names:                                                     # every star that's seen is on one of its five floors
    if p.startswith("floors"):
        check(p + " stars' floors", [k for k, f in readers.star_floors(*pic(p), 1 if "_w1" in p else 2).items() if f not in readers.STAR_AT[k]], [])
check("stars spilling over", [readers.star_floors(*pic(p), w) for p, w in (("floors_w1@stars1628", 1), ("floors@stars1628", 2))],
      [{"Taurus": 6, "Aries": 8, "Libra": 13, "Sagittarius": 17, "Virgo": 23, "Gemini": 40}, {"Leo": 58, "Scorpio": 59}])
im, L = pic("contracts")                    # another contract: every changing part of the menu looks different
q = im.copy()
for a in ((1041, 105, 1165, 133), (1185, 105, 1291, 133), (915, 156, 962, 186), (1026, 150, 1290, 188), (916, 190, 1346, 262), (748, 268, 1460, 770)):
    x0, y0, x1, y1 = L.box(readers._box(*a))
    q[y0:y1, x0:x1] = np.random.default_rng(1).integers(0, 255, (y1 - y0, x1 - x0, 3), np.uint8)
check("any other contract", (menus.showing(q, L, beside), menus.SCREENS["contracts"].score(q, L)), ("contracts", 1.0))
for p, want in (("contracts@parsec1", (640, 401, 17, (138700000, 283300000), True)), ("contracts@parsec2", (638, 375, 13, (84240000, 199900000), False))):
    im = cv2.imread(os.path.join(PICS, p + ".png"))      # as taken over Parsec; never learned from
    L = ec.Layout(ec._find_mauve(im))
    check(p, (*(readers.field(im, L, k) for k in ("contract", "points", "contract_floor")), readers.progress(im, L), readers.auto_complete(im, L)), want)
check("drones", [readers.drone_mode(*pic("home@drones_" + k)) for k in readers.DRONES], readers.DRONES)
check("paused", [readers.paused(*pic(k), w) for k in ("home@valley_paused", "home") for w in readers.PAUSES], [True, True, False, False])
check("paused elsewhere", [readers.paused(*pic(k), w) for k in ("floors", "resources") for w in readers.PAUSES], [None] * 4)
check("floor on a page", [readers.floor_on_page(*pic(k), w) for k, w in (("floors", 2), ("floors_w1", 1), ("home", 1), ("home", 2))], [46, 0, None, None])
check("drones elsewhere", [readers.drone_mode(*pic(k)) for k in ("home", "floors", "resources")], ["off", None, None])
for t, v in (("17.44m", 17440000), ("98.46b", 98460000000), ("336", 336), ("1.571t", 1571000000000), ("17..4m", None), ("", None)):
    check("number " + t, readers.number(t), v)
# a contract's bar fills up behind its number: dark, half and fully green (painted from the bar's own green)
im, L = pic("contracts")
x0, y0, x1, y1 = L.box(readers.FIELDS["progress"])
gx = L.pt(*readers.S(1012, 245))[0]
for share in (0, .3, .5, .7, 1):
    q = im.copy()
    w = int((x1 - x0) * share)
    if w:
        a = q[y0:y1, x0:x0 + w].astype(float)
        dark = np.median(a, 1, keepdims=True)
        k = np.clip((a.min(2, keepdims=True) - dark.min(2, keepdims=True)) / (250 - dark.min(2, keepdims=True)), 0, 1)
        green = im[y0:y1, gx:gx + 1].astype(float)
        q[y0:y1, x0:x0 + w] = (green * (1 - k) + 255 * k).astype(np.uint8)
    check(f"contract bar {share:.0%} full", readers.progress(q, L), (17440000, 213300000))
    if share == .7:
        cv2.imwrite(os.path.join(os.environ.get("TEMP", "."), "bar70.png"), q[y0 - 10:y1 + 10, x0 - 60:x1 + 60])
im, L = pic("home")
t0 = time.perf_counter()
for _ in range(200):
    menus.SCREENS["home"].ok(im, L)
us = (time.perf_counter() - t0) * 5000
if us > 500:
    bad.append(f"a screen check takes {us:.0f} microseconds: too slow")
print("\n".join(bad) or f"all right: {len(names)} pictures, {len(tools_glyphs.fields())} numbers, a screen check takes {us:.0f} microseconds")
sys.exit(bool(bad))
