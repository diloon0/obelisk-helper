"""The event's gift boxes: found only where one is, and what the helper taps to get there. Pretend game, nothing written.
python tests/test_gifts.py [folder of menu pictures]"""
import glob, os, sys, tempfile, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "hits", "menu_pictures")
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import numpy as np      # noqa: E402
import app, chores, gifts, menus, steps, tracker      # noqa: E402
import event_collector as ec      # noqa: E402

app.TESTING = False
tracker.WRITE, app.GIFTS_CSV = True, os.path.join(tempfile.mkdtemp(), "data", "gifts.csv")       # not the real one
steps.record, steps.picture = lambda *a: done.append(a[1:3]), lambda *a, **k: None
done = []


def layout(im):
    return ec.Layout(ec._find_mauve(im) or (369, 45, 2.041994750656168))


# --- a gift box is seen in its spot at every window size, and nowhere else
P = {os.path.basename(f)[:-4]: cv2.imread(f) for f in glob.glob(os.path.join(PICS, "*.png"))
     if os.path.basename(f).startswith(("event@", "home@parsec", "home.", "store.", "sell.", "pets_"))}
gift = P["event@parsec_gift"]
L = layout(gift)
assert gifts.spot(gift, L) == 5
for k in (1.4776, 1.25, 0.7, 0.66):
    q = cv2.resize(gift, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
    assert gifts.spot(q, ec.Layout((L.x0 * k, L.y0 * k, L.s * k))) == 5, k
for n, im in P.items():
    if n != "event@parsec_gift":
        assert gifts.scores(im, layout(im)).max() < 0.5, n
x0, y0 = L.pt(gifts.SPOTS[5][0] - 14, gifts.SPOTS[5][1] - 22)
x1, y1 = L.pt(gifts.SPOTS[5][0] + 17, gifts.SPOTS[5][1] + 15)
box = gift[y0:y1, x0:x1]
fight = P["event@parsec_fight"]
for i in range(22):                                           # the real box, moved to every spot
    q = fight.copy()
    x, y = L.pt(gifts.SPOTS[i][0] - 14, gifts.SPOTS[i][1] - 22)
    q[y:y + box.shape[0], x:x + box.shape[1]] = box
    assert gifts.spot(q, L) == i, i
    tx, ty = L.pt(*gifts.tap_at(i))
    assert x < tx < x + box.shape[1] and y < ty < y + box.shape[0]
assert gifts.spot((gift * 0.45).astype(np.uint8), L) is None      # dimmed between two waves: not now

# --- the way there: a pretend game that answers taps like the real one
LAY, tap_log = L, []
VIEWS = {"home": P["home@parsec1"], "fight": fight, "other": P["event@parsec_refinery"], "enemy": P["event@parsec_enemy"],
         "flakes": P["event@parsec_flakes"], "gift": gift}
home = layout(VIEWS["home"])
assert (home.x0, home.y0) == (L.x0, L.y0)
REACT = {("home", "event"): "OPEN", ("fight", "menu_x"): "home", ("gift", "menu_x"): "home", ("other", "event_fight"): "fight",
         ("enemy", "event_panel"): "fight", ("flakes", "event_panel_flakes"): "fight", ("gift", "gift"): "fight"}
state = {"view": "home", "opens": "fight", "deaf": 0, "front": False}


def tap(x, y, hold=0.05):
    near = [n for n, (p, _) in menus.BUTTONS.items() if max(abs(np.subtract(L.pt(*p), (x, y)))) < 3]
    if state["view"] == "gift" and max(abs(np.subtract(L.pt(*gifts.tap_at(5)), (x, y)))) < 3:
        near = ["gift"]
    tap_log.append((state["view"], near[0] if near else (x, y)))
    if state["deaf"]:
        state["deaf"] -= 1
        return
    new = REACT.get(tap_log[-1])
    assert new, f"tapped something it never should: {tap_log[-1]}"
    state["view"] = state["opens"] if new == "OPEN" else new


ec.capture = lambda h: VIEWS[state["view"]]
ec.look = lambda h, read, boxes=None: read(VIEWS[state["view"]])


def engine(view, opens="fight", **settings):
    e = app.Engine({"stars_on": False, **settings})
    e.logs, e.ptr.tap, e.ptr.release = [], tap, lambda: None
    e.log = e.logs.append
    e.clicks.touching = lambda: state["front"]
    e.save_shot = lambda im, kind: e.logs.append("shot " + kind)
    e.running, e.touching = True, False
    state.update(view=view, opens=opens, deaf=0, front=False)
    tap_log.clear()
    return e


def ticks(e, n, dt=0.2):
    t0 = time.time()
    for k in range(n):
        e.touching = state["front"]
        e.gift_watch(t0 + k * dt, 1, VIEWS[state["view"]], L)
    return [b for _, b in tap_log]


e = engine("home"); assert ticks(e, 20) == ["event"] and state["view"] == "fight"
e = engine("home"); now = time.time()              # the picture right after it opened is still the old one
for k in range(3):
    e.gift_watch(now + k * 0.2, 1, VIEWS["home"], L)
assert [b for _, b in tap_log] == ["event"]
e = engine("home", "other"); assert ticks(e, 20) == ["event", "event_fight"] and state["view"] == "fight"
e = engine("home", "enemy"); assert ticks(e, 20) == ["event", "event_panel"]
e = engine("home", "flakes"); assert ticks(e, 20) == ["event", "event_panel_flakes"]
e = engine("home", "gift"); assert ticks(e, 30) == ["event", "gift"] and state["view"] == "fight"
assert e.logs == ["shot gift", "Collected a gift box from the event (1 so far)."], e.logs
rows = lambda: tracker.load(app.GIFTS_CSV)      # noqa: E731
assert [(r["gifts"], r["collected_by"]) for r in rows()] == [("1", "helper")], rows()
e = engine("gift"); state["deaf"] = 1; assert ticks(e, 20) == ["gift", "gift"] and len(rows()) == 2      # an ignored tap
e = engine("gift"); state["deaf"] = 99; assert ticks(e, 40) == ["gift"] * 3 and "still there" in e.logs[-1]     # then a pause
assert ticks(e, 5) == ["gift"] * 3
e = engine("home"); state["deaf"] = 99; assert ticks(e, 40) == ["event"] * 3 and "Couldn't open" in e.logs[-1]
for why in ("front", "running", "gifts_on", "TESTING"):       # you're in the game / paused / switched off / a test copy
    e = engine("gift")
    if why == "front":
        state["front"] = True
    elif why == "running":
        e.running = False
    elif why == "gifts_on":
        e.s["gifts_on"] = False
    else:
        app.TESTING = True
    assert ticks(e, 10) == [], why
    app.TESTING = False
e = engine("gift"); e.star_live_t = time.time() + 100; assert ticks(e, 5) == []      # a star is tapped first

# --- the gift log: every box once, and the time spent looking
def look(e, view, t, n=1, dt=0.2):
    for k in range(n):
        state["view"] = view
        e.gift_watch(t + k * dt, 1, VIEWS[view], L)
    return t + n * dt


def fresh(view="fight"):
    if os.path.exists(app.GIFTS_CSV):
        os.remove(app.GIFTS_CSV)
    return engine(view), time.time()


e, t = fresh(); t = look(e, "fight", t, 3100)                       # 620 s of looking, no box: noted after 10 min
assert [(r["gifts"], r["watched_min"]) for r in rows()] == [("0", "10.0")], rows()
t = look(e, "gift", t); t = look(e, "fight", t, 20)
assert [r["gifts"] for r in rows()] == ["0", "1"] and 0.2 < float(rows()[1]["watched_min"]) < 0.5, rows()
assert "(1 so far, about one every 0.2 hours of watching)" in e.logs[-1], e.logs
e.event_next = t + 1e6                                             # away from the event isn't looking
e.gift_secs = 0; look(e, "home", t, 3000); look(e, "fight", t + 600); assert e.gift_secs < 1
e, t = fresh(); t = look(e, "gift", t); e.event_next = t + 1e6      # a chore closes the event right after the tap
t = look(e, "home", t, 20); assert not rows(); look(e, "fight", t, 20); assert [r["gifts"] for r in rows()] == ["1"]
e, t = fresh(); t = look(e, "gift", t); t = look(e, "fight", t, 3); look(e, "gift", t); assert not rows()   # only dimmed
e, t = fresh(); t = look(e, "gift", t); real_time = time.perf_counter; skip = [0.0]       # taken, but the next picture is an old one
time.perf_counter = lambda: skip.__setitem__(0, skip[0] + .01) or real_time() + skip[0]
e.gift_watch(t, 1, VIEWS["gift"], L); time.perf_counter = real_time
assert state["view"] == "fight" and not any("still there" in s for s in e.logs), e.logs
look(e, "fight", t, 20); assert [r["gifts"] for r in rows()] == ["1"] and [b for _, b in tap_log] == ["gift"]
e, t = fresh(); e.star_live_t = t + 100; t = look(e, "gift", t, 3); look(e, "fight", t, 20)        # the game took it itself
assert not tap_log and [r["collected_by"] for r in rows()] == ["game or you"] and "without the helper's tap" in e.logs[-1]
e, t = fresh(); real = tracker._append                              # the file is open in Excel: nothing lost


def locked(*a):
    raise PermissionError


tracker._append = locked; t = look(e, "gift", t); look(e, "fight", t, 20); assert not rows() and "(1 so far" in e.logs[-1]
tracker._append = real; e.gift_row(time.time(), 0); assert [r["gifts"] for r in rows()] == ["1", "0"] and not e.gift_rows
assert gifts.total([]) == "0 so far"
# the event is over: no button, nothing tapped, said once
over = VIEWS["home"].copy(); x, y = L.pt(825.6, 741.3); over[y - 45:y + 45, x - 45:x + 45] = (160, 220, 250); VIEWS["over"] = over
e = engine("over"); assert ticks(e, 400) == [] and sum("Event button" in t for t in e.logs) == 1
# a popup over everything, another menu or the Store: nothing tapped here
VIEWS["dim"] = (fight * 0.4).astype(np.uint8)
e = engine("dim"); assert ticks(e, 10) == []
# chores and the farming list close the event first
e = engine("fight"); e.leave_event(1, L); assert [b for _, b in tap_log] == ["menu_x"] and state["view"] == "home"
e = engine("home"); e.leave_event(1, L); assert not tap_log
# waiting on the event isn't "a menu was left open"
e = engine("fight"); assert e.gifts_wanted() and menus.SCREENS["event"].ok(fight, L) and chores.menu_x(fight, L)
print("all right: gift boxes")
