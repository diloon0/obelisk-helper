"""Chores must not keep the helper from tapping stars (Dylan, Dec 23) - and never tap one where a popup could be.
Pretend game: a drifting star on a saved picture.   python tests/test_star_glance.py [folder of menu pictures]"""
import os, sys, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "hits", "menu_pictures")
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import app, bombs, chores, menus      # noqa: E402
import event_collector as ec      # noqa: E402

mine, L0 = cv2.imread(os.path.join(PICS, "home.png")), ec.Layout((369, 45, 2.041994750656168))
assert mine is not None, "no pictures in " + PICS
app.TESTING = False
sys.argv = ["x"]                       # let star_step "tap" (the taps are only noted here)
view, t0 = [mine], [0.0]


def engine():
    e = app.Engine({"stars_on": True, "star_shot": False, "super_stars_on": False, "lootbug_on": True})
    e.taps = []
    e.ptr.tap = lambda x, y, hold=0.05: e.taps.append((x, y))
    e.ptr.release = lambda: None
    e.feed_floor = lambda img, L: None
    e.note_star_look = lambda: None
    e.took_over = lambda: False
    e.running, t0[0] = True, time.time()
    return e


def star():                            # drifts at a real star's speed, across open ground
    return L0.pt(400 + 50 * (time.time() - t0[0]), 300)


app.HITS = os.path.join(os.environ.get("TEMP", "."), "star_glance_test")
ec.capture = lambda h: view[0]
app.stars.find_stars = lambda img, L: [(*star(), 100)]


def chore(e, secs):                    # what every chore does: act, then look
    end = time.time() + secs
    while time.time() < end:
        time.sleep(0.08)
        e._frame(1)


e = engine(); chore(e, 1.5); assert e.taps, "a star during a chore wasn't tapped"
x, y = e.taps[0]; assert abs(y - L0.pt(0, 300)[1]) < 10
e = engine(); e.star_hold = True; chore(e, 1.0); assert not e.taps
e.star_hold = False; chore(e, 0.4); assert e.taps, "followed while held back, so tapped at once afterwards"
e = engine(); e.star_quiet_until = time.time() + 60; chore(e, 1.0); assert not e.taps, "a lootbug popup may be opening"
e = engine(); e.running = False; chore(e, 1.0); assert e.taps, "stars are tapped while paused, too"
e = engine(); e.savecheck.held = True; chore(e, 1.0); assert not e.taps, "tapped on the wrong save"
view[0] = cv2.convertScaleAbs(mine, alpha=0.3)                     # a popup dims the mine
assert not menus.SCREENS["mine"].ok(view[0], L0)
e = engine(); chore(e, 1.0); assert not e.taps, "tapped with a popup open"
e = engine(); e.running = False; end = time.time() + 1.0
while time.time() < end:
    time.sleep(0.08); e.star_step(time.time(), view[0], L0)
assert not e.taps, "tapped with a popup open while paused"
view[0] = mine

# the "fire everything" chore: with a question open, no star tap may come between the press and the answer
e = engine(); order, state = [], {"c": "plain", "mode": "all"}
spots = {"fire": L0.pt(600, 900)}
bombs.selected = lambda img, L, k: True
bombs.fire_mode = lambda img, L: ((1, 1), "all")
bombs.fire_all_button = lambda img, L: spots["fire"]
bombs.slot_patch = lambda img, L, k: None
bombs.slot_differs = lambda a, b: False
bombs.button_colour = lambda img, L, p: state["c"]


def tap(x, y, hold=0.05):
    if (x, y) == spots["fire"]:
        order.append("fire"); state["c"] = "orange" if state["c"] == "plain" else "plain"
    else:
        order.append("STAR while asking" if state["c"] == "orange" else "star")


e.ptr.tap = tap
for k in ("purple", "d20"):
    assert e.fire_all_of(1, mine, L0, k, "test", restore=False)[2] == "fired"
    chore(e, 0.6)
assert order.count("fire") == 4 and "star" in order and "STAR while asking" not in order, order

# the lootbug search runs beside the rest
e = engine(); slow = chores.lootbug
chores.lootbug = lambda img, L: time.sleep(1.0) or slow(img, L)
longest = 0
for _ in range(30):
    t = time.time(); assert not e._do_chores(t, 1, mine, L0); longest = max(longest, time.time() - t); time.sleep(0.1)
assert longest < 0.2, f"held up for {longest:.2f} s"
print(f"stars during chores: all right (longest hold-up by the lootbug search {longest * 1000:.0f} ms)", flush=True)
os._exit(0)
