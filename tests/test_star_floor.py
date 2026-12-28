"""A star's floor, and the mine's, is read only once the floor list has finished drawing (Dec 24: right after a page opens the
stars are missing for a moment, or still the other page's). Pretend game, nothing tapped or written."""
import os, sys, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import event_collector as ec, navigate, readers, steps      # noqa: E402

W1, W2 = {"Libra": 4, "Aries": 26}, {"Gemini": 60}
steps.picture = steps.record = lambda *a, **k: None
page, t0 = [1], [0.0]


def turn(w):
    page[0], t0[0] = w, time.perf_counter()
    return "floors_w1" if w == 1 else "floors"


def showing():
    ms = (time.perf_counter() - t0[0]) * 1000
    if page[0] == 1:
        return {} if ms < 50 else W1                              # not drawn yet
    return {"Libra": 46} if ms < 35 else {} if ms < 50 else W2    # the other page's, then none


def look(h, read, boxes=None):
    time.sleep(0.008)
    return read(None)


ec.look = look
readers.star_floors = lambda im, L, w: showing()
readers.world_2_empty = lambda im, L: False
hidden, last_one = [], [62]
readers.star_covered, real_last = lambda im, L, w: [f for f in hidden if readers.world_of(f) == w], readers.last_floor
readers.last_floor = lambda im, L, w: last_one[0]
for start in (1, 2):
    for name, want in (("Aries", 26), ("Libra", 4), ("Gemini", 60), ("Virgo", 0)):
        n = navigate.Nav(None, 1, ec.Layout((0, 0, 1.0)), lambda: False, "test")
        n.go_to = lambda s: turn(start)
        n.tap = lambda b, e, step=None: turn(int(b[-1]))
        t = time.perf_counter()
        assert n.star_floor(name) == want, (start, name)
        assert time.perf_counter() - t < 1.0
# the same for the floor the mine is on: a page just opened has no green button yet, or shows the other page's
mine = [36]


def state(im, L, f):
    ms, w = (time.perf_counter() - t0[0]) * 1000, page[0]
    if ms < 35:
        return "here" if f - readers.FIRST[readers.world_of(f)] == mine[0] - readers.FIRST[3 - w] else "other"
    return None if ms < 50 else "here" if ms > 70 and f == mine[0] else "other"


readers.floor_state = state
for start in (1, 2):
    for mine[0] in (1, 19, 36, 42, 43, 56, 61, 62):
        n = navigate.Nav(None, 1, ec.Layout((0, 0, 1.0)), lambda: False, "test")
        n.go_to = lambda s: turn(start)
        n.tap = lambda b, e, step=None: turn(int(b[-1]))
        t = time.perf_counter()
        assert n.floor() == mine[0], (start, mine)
        assert n.floor(mine[0]) == mine[0] and time.perf_counter() - t < 1.5
n = navigate.Nav(None, 1, ec.Layout((0, 0, 1.0)), lambda: True, "test")
n.go_to = lambda s: turn(1)
try:
    n.star_floor("Aries")
    raise AssertionError("carried on while you're in the game")
except navigate.Stop:
    pass
for start in (1, 2):                                       # both pages at once
    n = navigate.Nav(None, 1, ec.Layout((0, 0, 1.0)), lambda: False, "test")
    n.go_to = lambda s: turn(start)
    n.tap = lambda b, e, step=None: turn(int(b[-1]))
    assert n.stars_now() == {**W1, **W2}
    # a star that isn't seen: under the update notice if one of its floors is there, unless it can also be on a locked floor
    for hidden[:], last_one[0], scorpio, taurus in (([25, 27], 62, 27, 27), ([25, 27], 58, 0, 27), ([27, 36], 62, 0, 0), ([], 62, 0, 0), ([25, 27], None, 0, 0)):
        assert n.star_floor("Scorpio") == scorpio and n.star_floor("Taurus") == taurus, (hidden, last_one)
        on = n.stars_now(); assert on.get("Scorpio", 0) == scorpio and on["Aries"] == 26 and on["Gemini"] == 60, on
    hidden[:], last_one[0] = [], 62
readers.last_floor = real_last
assert readers.star_deduced("Cancer", [], 62) is None and readers.star_deduced("Cancer", [], 46) == 0
# floors locked after a prestige: the list ends early
last = [53]
readers.floor_state = lambda im, L, f: None if time.perf_counter() - t0[0] < .05 or f > last[0] else "here" if f == 44 else "other"
readers.world_2_locked = lambda im, L: last[0] < 43          # (its page can't be opened then)
for last[0] in (30, 42):
    n = navigate.Nav(None, 1, ec.Layout((0, 0, 1.0)), lambda: False, "test")
    n.go_to, n.tap = lambda s: turn(1), None
    assert n.deepest() == last[0]
for start in (1, 2):
    for last[0], go, want in ((53, 56, 0), (53, 54, 0), (53, 44, 44), (44, 62, 0)):
        n = navigate.Nav(None, 1, ec.Layout((0, 0, 1.0)), lambda: False, "test")
        n.go_to = lambda s: turn(start)
        n.tap = lambda b, e, step=None: turn(int(b[-1]))
        t = time.perf_counter()
        assert n.floor(go) == want and n.deepest() == last[0] and time.perf_counter() - t < 1.5, (start, go, last)
readers.floor_state = lambda im, L, f: None if f in (50, 60) or f > 61 else "other"       # something covers a button: not locked, unclear
n.settled = lambda fn, boxes, patience=0: fn(None, None)
assert n.floor(60) is None and n.deepest() is None
# after a prestige world 2's button works, but its page is empty (Dec 28: "couldn't read the floor list", so no climbing)
empty = [True]
readers.world_2_locked, readers.world_2_empty = lambda im, L: False, lambda im, L: empty[0] and page[0] == 2 and last[0] < 43
readers.floor_state = lambda im, L, f: None if time.perf_counter() - t0[0] < .05 or f > last[0] or readers.world_of(f) != page[0] else "here" if f == 28 else "other"
for start in (1, 2):
    for last[0], go, want in ((36, 50, 0), (36, 37, 0), (36, 28, 28), (42, 43, 0), (42, 28, 28), (36, None, 28), (42, None, 28), (43, None, 28), (44, None, 28), (43, 44, 0)):
        n = navigate.Nav(None, 1, ec.Layout((0, 0, 1.0)), lambda: False, "test")
        n.go_to = lambda s: turn(start)
        n.tap = lambda b, e, step=None: turn(int(b[-1]))
        t = time.perf_counter()
        assert n.floor(go) == want and n.deepest() == last[0] and time.perf_counter() - t < 2.0, (start, go, last)
last[0], empty[0] = 42, False                                            # nothing to see and no notice either: still unclear
n.settled = lambda fn, boxes, patience=0: fn(None, None)
turn(2); t0[0] = 0
assert readers.last_floor(None, None, 2) is None and readers.floor_on_page(None, None, 2) is None
print("a star's floor: all right")
