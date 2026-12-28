"""All the resources for the phone: every row read right at every window size, the other tab's rows never taken for this
one's, and when the helper may open the window. Pretend game made of real pictures, nothing written.
python tests/test_resources.py [folder of menu pictures]"""
import os, sys, tempfile, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "hits", "menu_pictures")
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import app, menus, navigate, phone, readers, steps      # noqa: E402
import event_collector as ec      # noqa: E402

FILES = {"star": "resources_star", "bag": "resources", "w1": "resources_w1", "w2": "resources_w2"}
P = {t: cv2.imread(os.path.join(PICS, f + ".png")) for t, f in FILES.items()}
P["home"] = cv2.imread(os.path.join(PICS, "home.png"))
P["contracts"] = cv2.imread(os.path.join(PICS, "contracts.png"))
L = ec.Layout(ec._find_mauve(P["star"]))
WANT = {t: readers.rows(P[t], L, t) for t in FILES}

# --- the numbers (checked by eye against the pictures, Dec 24)
assert WANT["star"] == {"Super Stars": ["29"], "Aries": ["36"], "Taurus": ["85"], "Gemini": ["851"], "Leo": ["233"], "Virgo": ["7"], "Libra": ["0"],
                        "Scorpio": ["37"], "Sagittarius": ["713"]}         # (Cancer: an empty row, not discovered)
new = cv2.imread(os.path.join(PICS, "resources_star@twelve.png"))           # Dec 27: with Cancer, Capricorn and Aquarius
for k in (1, .8, 1.5):
    im = cv2.resize(new, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
    assert readers.rows(im, ec.Layout(tuple(v * k for v in ec._find_mauve(new))), "star") == {
        "Super Stars": ["71"], "Aries": ["86"], "Taurus": ["322"], "Gemini": ["12"], "Cancer": ["54"], "Leo": ["253"], "Virgo": ["10"],
        "Libra": ["264"], "Scorpio": ["333"], "Sagittarius": ["264"], "Capricorn": ["82"], "Aquarius": ["0"]}, k
assert len(WANT["bag"]) == 15 and WANT["bag"]["Divine Chests"] == ["0"] and WANT["bag"]["Drone Points"] == ["2.179m"] and WANT["bag"]["Valley Veins"] == ["73870"]
assert len(WANT["w1"]) == 26 and WANT["w1"]["Tin"] == ["10.80m", "17.59m"] and WANT["w1"]["Cranium"] == ["21.09m", "3.717m"]
assert len(WANT["w2"]) == 14 and WANT["w2"]["Sandcasium"] == ["280", "226.1m"] and WANT["w2"]["Cocore"] == ["6.906m", "47.06m"]
assert not any(None in r for t in WANT.values() for r in t.values())
for k in (.677, .85, 1.25):
    for t in FILES:
        im = cv2.resize(P[t], None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
        got = readers.rows(im, ec.Layout((L.x0 * k, L.y0 * k, L.s * k)), t)
        assert list(got) == list(WANT[t]), (k, t)
        for n in got:                                       # unclear is allowed, wrong never
            assert all(a in (None, b) for a, b in zip(got[n], WANT[t][n])), (k, t, n, got[n])
        if k == .677:                                       # the size on the desktop over Parsec
            assert got == WANT[t], (k, t)
im = P["star"].copy(); x0, y0, x1, y1 = L.box(readers.row_box(0, "ore")); im[y0:y1, x0:x0 + 30] = 170      # something in the way
assert readers.rows(im, L, "star")["Super Stars"] == [None]
A = navigate.alike
assert A({"a": ["100"]}, {"a": ["104"]}) and not A({"a": ["100"]}, {"b": ["100"]}) and not A({"a": ["100"]}, {"a": ["900"]}) and not A(None, {})

# --- a pretend game that answers taps
steps.record, steps.picture = lambda *a: None, lambda *a, **k: None
TAP = {("home", "resources"): "bag", **{(a, "res_" + b): b for a in FILES for b in FILES if a != b}, **{(a, "resources_x"): "home" for a in FILES}}
state = {"view": "home", "old": None, "until": 0.0, "front": False, "deaf": False}
taps, opened = [], []


def tap(x, y, hold=.05):
    near = [n for n, (p, _) in menus.BUTTONS.items() if max(abs(a - b) for a, b in zip(L.pt(*p), (x, y))) < 3 and (state["view"], n) in TAP]
    taps.append((state["view"], near[0] if near else (x, y)))
    assert near, f"tapped something it never should: {taps[-1]}"
    if state["deaf"]:
        return
    state["old"], state["until"] = state["view"], time.perf_counter() + .06
    state["view"] = TAP[taps[-1]]


def picture():
    """Right after a tab opens, its button already shows, but the list is still the other tab's."""
    im = P[state["view"]]
    if time.perf_counter() < state["until"] and state["old"] in FILES and state["view"] in FILES:
        x0, y0, x1, y1 = L.box(readers._box(200, 160, 600, 660))
        im = im.copy(); im[y0:y1, x0:x1] = P[state["old"]][y0:y1, x0:x1]
    return im


ec.capture = lambda h: picture()
ec.look = lambda h, read, boxes=None: read(picture())


def engine(view="home", **k):
    e = app.Engine({"stars_on": False})
    e.logs = []
    e.log, e.ptr.tap, e.ptr.release = e.logs.append, tap, lambda: None
    e.clicks.touching = lambda: state["front"]
    e.phone = phone.Phone(tempfile.mkdtemp(), print, locked=lambda t: False, write=False)
    e.phone.res_ask = time.time()
    e.running, e.touching = True, False
    e.__dict__.update(k)
    state.update(view=view, old=None, until=0.0, front=False, deaf=False)
    taps.clear()
    return e


go = lambda e: e.phone_resources(time.time(), 1, P[state["view"]], L)      # noqa: E731
app.TESTING = False
e = engine(); t0 = time.perf_counter()
assert go(e) and e.phone.res["tabs"] == WANT and not e.phone.res_ask and not e.phone.res_error, e.phone.res_error
took = time.perf_counter() - t0
assert state["view"] == "home" and [b for _, b in taps] == ["resources", "res_star", "res_bag", "res_w1", "res_w2", "resources_x"], taps
assert "read all the resources" in e.logs[-1] and took < 4
e = engine(running=False); assert go(e) and e.phone.res["tabs"] == WANT                     # paused: you asked for it just now
e = engine("contracts", running=False); assert not go(e) and not taps and "paused" in e.phone.res_error      # but your menu stays open
e = engine(touching=True); assert not go(e) and not taps and "in use" in e.phone.res_error
e = engine(); e.phone.locked = lambda t: True; assert not go(e) and not taps
e = engine(); app.TESTING = True; assert not go(e) and not taps; app.TESTING = False
e = engine(); e.farm.stay = True; assert not go(e) and not taps and e.phone.res_ask            # it waits for its moment
e = engine(); e.star_live_t = time.time(); assert not go(e) and not taps and e.phone.res_ask
e = engine(); state["front"] = True; assert go(e) and "opened while" in e.phone.res_error and not taps      # you go into the game
e = engine(); e.phone.res = {"at": 5, "tabs": {"star": {}}}; state["deaf"] = True
assert go(e) and "Couldn't" in e.phone.res_error and e.phone.res["at"] == 5                    # the last numbers stay

# --- the phone's side
now = time.time(); lock = [False]
p = phone.Phone(tempfile.mkdtemp(), print, locked=lambda t: lock[0]); p.copy = {"beat": now}
assert p.status(now)["res"] == {"at": 0, "asked": False, "error": ""}
assert p.order("/resources", {}, now) == (200, {"ok": True}) and p.status(now)["res"]["asked"]
p.order("/resources", {}, now + 9); assert p.res_ask == now                                    # asked twice: once is enough
e = engine(); e.phone = p; e.status = "Running"
p.publish(now + 30, e, "stars"); assert p.res_ask
p.publish(now + 70, e, "stars"); assert not p.res_ask and "try again" in p.status(now)["res"]["error"]
p.order("/resources", {}, now); assert not p.res_error
p.res_done(WANT, now=now); assert p.status(now)["res"] == {"at": now, "asked": False, "error": ""}
q = phone.Phone(p.folder, print); assert q.res == {"at": now, "tabs": WANT}                    # still there after a restart
lock[0] = True; assert p.order("/resources", {}, now) == (200, {"lockdown": True}) and not p.res_ask
print(f"resources: all right (four tabs in {took:.1f} s)")
