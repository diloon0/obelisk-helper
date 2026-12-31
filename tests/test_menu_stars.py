"""Stars are also caught while the to-do list reads the Stargazing cards, but never between the taps of a purchase (Dec 30).
Pretend game, no pictures needed.   python tests/test_menu_stars.py"""
import os, sys, tempfile, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import numpy as np      # noqa: E402
import app, menus, navigate, stargaze as g, steps      # noqa: E402
import event_collector as ec      # noqa: E402

app.TESTING = False
sys.argv = ["x"]                                             # let star_step "tap" (the taps are only noted here)
app.HITS = tempfile.mkdtemp()
steps.record, steps.picture = lambda *a: None, lambda *a, **k: None
L, t0 = ec.Layout((161, 46, 1.4698)), time.time()
shot = np.zeros((1540, 2472, 3), np.uint8)
ec.capture, ec.find_canvas = lambda h: shot, lambda im: (161, 46, 1.4698)
mine = [True]
menus.SCREENS["mine"].ok = lambda im, l_: mine[0]
SPAN = 8.0                                                   # a star crosses the mine in about that time, then the next one comes


def star(now=None):
    a = ((now or time.time()) - t0) % SPAN
    return L.pt(300 + 50 * a, 300 + 30 * a)


app.stars.find_stars = lambda img, L_: [(*star(), 100)]
state = {"at": 0, "level": 3}
menus.SCREENS["stargazing_stars"].score = lambda im, l_: 1.0
TAB = L.pt(*menus.BUTTONS["sg_stars"][0])
NAMES = list(g.STARS)


def cards(img, L_, tab, asking=False):                       # four cards in view, scrolled by the wheel
    return [] if asking else [{"name": n, "level": state["level"] if n == "Capricorn" else 5, "most": 20, "price": g.price(n, state["level"] + 1 if n == "Capricorn" else 6),
                               "have": 9999, "lit": True, "y": 400.0 + 90 * i} for i, n in enumerate(NAMES[state["at"]:state["at"] + 4])]


g.cards = cards
ec.look = lambda top, read, boxes=None: (time.sleep(.02), read(shot))[1]


def engine():
    e = app.Engine({"stars_on": True, "star_shot": False, "super_stars_on": False})
    e.taps, e.running = [], True
    e.ptr.release = lambda: None
    e.feed_floor, e.note_star_look, e.took_over = lambda img, L_: None, lambda: None, lambda: False
    e.clicks.touching = lambda: False

    def tap(x, y, hold=.05):
        e.ptr.last = (x, y)
        if (x, y) == TAB:
            e.taps.append("tab")
        elif x > L.pt(840, 0)[0]:
            e.taps.append("buy")
            e.bought = time.time()
        else:
            assert max(abs(a - b) for a, b in zip((x, y), star())) < 40, "tapped beside the star"
            e.taps.append("star")

    def wheel(x, y, n):
        if e.ptr.last and e.ptr.last[0] < L.pt(840, 0)[0]:       # the game turns the half that was tapped last (Dec 31)
            return
        state["at"] = max(0, min(len(NAMES) - 4, state["at"] - n // 4 if n > 0 else state["at"] + 1))
        time.sleep(.05 * abs(n))
    e.ptr.tap, e.ptr.wheel = tap, wheel
    return e


def nav(e):
    n = navigate.Nav(e.ptr, 1, L, e.clicks.touching, "to-do", lambda: e.menu_stars(1))
    n.star_tab = lambda tab: True
    return n


e = engine()
got = nav(e).read_cards("stars")
assert list(got) == NAMES and got["Capricorn"]["level"] == 3, list(got)
assert set(e.taps) == {"star", "tab"} and e.taps.count("tab") <= e.taps.count("star"), e.taps      # (the page is tapped before it's scrolled on)

mine[0] = False                                              # something covers the mine: only the reading goes on
e = engine()
assert nav(e).read_cards("stars") and not e.taps
mine[0] = True

e = engine()                                                 # a purchase: its new level shows after 1 s, and no star is tapped meanwhile
real = g.cards


def slowly(img, L_, tab, asking=False):
    if getattr(e, "bought", None) and time.time() - e.bought > 1:
        state["level"] = 4
    return real(img, L_, tab, asking)


g.cards = slowly
what, c = nav(e).buy("Capricorn", 4)
assert what == "bought" and c["paid"] == g.price("Capricorn", 4), (what, c)
assert e.taps.count("buy") == 1 and e.taps[-1] == "buy", e.taps

e = engine()                                                 # you start using the game: it stops at once
e.clicks.touching = lambda: True
try:
    nav(e).read_cards("stars")
    raise AssertionError("went on")
except navigate.Stop:
    pass
assert not e.taps
print("stars while reading the Stargazing cards: all right", flush=True)
os._exit(0)
