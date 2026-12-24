"""The farming list inside the helper: when it may act, and what it holds back. Pretend game, nothing written."""
import os, sys, tempfile
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], "--no-lock"]
sys.path[:0] = [HERE, os.path.join(HERE, "tests")]
import app, event_collector as ec, farming, navigate      # noqa: E402
farming.FILE = os.path.join(tempfile.mkdtemp(), "farm_tasks.json")
from test_farming import Pretend, T      # noqa: E402

class Box:                                                      # what looks for instructions from Augury
    seen, next = [], 0

    def check(self, now):
        self.seen.append(now)
        raise RuntimeError("pretend trouble")


e = app.Engine({"bomber_on": True, "bomb_by_drones": False, "star_farm_on": True, "star_farm": "Gemini"})
g = Pretend()
made = []
navigate.Nav = lambda ptr, top, L, stop, name: made.append(stop) or g
e.ptr.release = lambda: None
e.clicks._front = lambda: front[0]                             # which window is in front
e.clicks._input_age = lambda: age[0]
GAME, OTHER = 111, 222
front, age = [OTHER], [0.0]
e.clicks.top = GAME


def farm_list(*a):
    e.touching = e.clicks.touching()                           # as tick() does
    return e.farm_list(*a)


assert e.bomber_active() and e.star_farming()

e.farm.set_tasks([T("ore", 9e9, "Lapis", 43, "auto", "plenty"), T("vein", 9e9, "Beach Veins", 50, "rainbow"), T("gold", 9e12)])
e.farm.switch(True)
assert not e.star_farming() and not e.bomber_active()          # the list decides now
e.running = True
assert not farm_list(1000.0, 1, None) and not made           # a test copy never taps
app.TESTING = False
e.running = False
assert not farm_list(1000.0, 1, None) and not made           # paused
e.running, front[0] = True, GAME
assert not farm_list(1000.0, 1, None) and not made           # you're using the game
front[0] = OTHER
assert farm_list(1000.0, 1, None) and e.farm.ready and (g.fl, g.auto) == (43, "plenty")
assert not e.bomber_active()                                   # autobombing: no floor bomber
front[0] = GAME
farm_list(1005.0, 1, None)
assert not e.farm.ready                                        # you used the game: confirm it all again
front[0] = OTHER
e.farm.skip()
assert not e.bomber_active()                                   # rainbow task, but the autobomb isn't confirmed off yet
farm_list(1010.0, 1, None)
assert g.auto is None and g.fl == 50 and g.drones == "g_rainbow" and e.bomber_active()
look = {"auto": False, "drones": "g_rainbow"}                  # you're in the game:
app.readers.autobomb_on = lambda img, L: look["auto"]          # the buttons in the picture decide
app.readers.drone_mode = lambda img, L: look["drones"]
front[0], uses = GAME, g.uses
for look["auto"], look["drones"], want in ((False, "g_rainbow", True), (True, "g_rainbow", False), (None, "g_rainbow", False),
                                           (False, "rainbow", False), (False, None, False), (False, "g_rainbow", True)):
    assert not farm_list(1012.0, 1, None, "picture") and e.bomber_active() == want, (look, want)
assert g.uses == uses and not e.farm.ready                     # nothing tapped; the list itself still waits for you
front[0] = OTHER
assert farm_list(1014.0, 1, None, "picture") and e.farm.ready and e.bomber_active()
e.farm.skip()
farm_list(1020.0, 1, None)
assert not e.bomber_active()                                   # no bombing
front[0], look["auto"], look["drones"] = GAME, False, "g_rainbow"
farm_list(1021.0, 1, None, "picture")
assert not e.bomber_active()                                   # not a rainbow task, whatever the buttons show
front[0] = OTHER
assert farm_list(1025.0, 1, None) and e.farm.ready           # you're away: set up again


class Took(Pretend):
    def top_bar(self, k):
        raise navigate.Stop


g = Took()
assert farm_list(1030.0, 1, None) and not e.farm.ready       # you took over midway
e.farm.switch(False)
assert e.bomber_active() and e.star_farming()                  # your own switches are back in charge
w = e.clicks                                                   # the rule itself: only the window in front counts
for front[0], age[0], want, left in ((GAME, 0, True, False), (OTHER, 0, False, False), (None, 0, False, False), (GAME, 299, True, False),
                                     (GAME, 301, False, True), (OTHER, 301, False, False), (GAME, 0, True, False)):
    assert (w.touching(), w.left_in_front()) == (want, left), (front, age)
taps, mine, held = [], [True], [False]                         # stars: the one thing that goes on in the game
e.ptr.tap = lambda *a: taps.append(a)
e.s["star_shot"] = False
app.HITS = tempfile.mkdtemp()
app.stars.find_stars = app.stars.find_super_stars = lambda img, L: []
e.star_tracker.update = lambda now, found, L: setattr(e.star_tracker, "tracks", [dict(id=1, seen=now, pts=[(now, 500, 500)])]) or e.star_tracker.tracks
e.star_tracker.ready, e.star_tracker.tap_point = lambda tr, L: True, lambda tr, t, L: (500, 500)
e.star_tracker.velocity = lambda tr: (1, 1)
app.menus.SCREENS = {"mine": type("Mine", (), {"ok": lambda self, img, L: mine[0]})()}
w.button_down = lambda: held[0]
sys.argv.remove("--no-lock")
for i, (front[0], mine[0], held[0], want) in enumerate(((GAME, True, False, 1), (GAME, False, False, 0), (GAME, True, True, 0),
                                                       (OTHER, True, True, 1), (OTHER, True, False, 1))):
    taps.clear()
    e.star_step(5000.0 + 10 * i, None, ec.Layout((369, 45, 2.042)))
    assert len(taps) == want, (i, taps)
sys.argv.append("--no-lock")
w.top = None
assert not w.touching()
e.inbox, e.log = Box(), lambda text: None
e.read_inbox(1040.0)
assert e.inbox.seen == [1040.0] and e.inbox.next == 1340.0     # trouble there never stops the helper
app.TESTING = True
e.read_inbox(1041.0)
assert e.inbox.seen == [1040.0]                                # a test copy leaves the instructions alone
# "Farm Contracts after bombing", with the list off: a look after each bombing, the arrow only for a new contract number
e.farm.switch(False); e.farm.owe_untick = e.touching = False
e.s.update(farm_contracts=True, star_farm_on=False)
app.TESTING, e.star_live_t, g.menu, g.ticked = False, 0, False, True
g.fl, g.c["need"], g.c["have"], g.arrows = 1, 1000.0, 0.0, 0
said = []; e.log = e.farm.tally.log = said.append


def contracts_after_bomb(bars, t):
    e.farm.tally.bombed(); e.fc_until = t + farming.CONTRACT_WATCH
    for k in range(60):
        if k == 5:
            g.c["have"] += bars
        g.t = t + .2 * k
        e.farm_contracts(g.t, 1, None)
    assert not g.menu and not e.fc_open


contracts_after_bomb(0, 2000.0); assert g.arrows == 1 and g.fl == g.c["floor"]      # the first look: the mine may be anywhere
contracts_after_bomb(400, 2100.0); assert g.arrows == 1
contracts_after_bomb(700, 2200.0); assert g.arrows == 2 and g.fl == g.c["floor"] and any("took 2 rainbow floors" in s for s in said), said
e.fc_until = 2310.0; e.farm_contracts(2300.0, 1, None); assert e.fc_open
e.touching = True; e.farm_contracts(2300.2, 1, None); assert not e.fc_open and e.fc_number is None      # you're in the game
e.touching = False; uses = g.uses; e.farm_contracts(2300.4, 1, None); assert g.uses == uses
assert not os.path.exists(farming.FILE)
app.TESTING = True
print("the list inside the helper: all right")
