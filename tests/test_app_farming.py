"""The farming list inside the helper: when it may act, and what it holds back. Pretend game, nothing written."""
import os, sys, tempfile
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], "--no-lock"]
sys.path[:0] = [HERE, os.path.join(HERE, "tests")]
import app, farming, navigate      # noqa: E402
farming.FILE = os.path.join(tempfile.mkdtemp(), "farm_tasks.json")
from test_farming import Pretend, T      # noqa: E402

class Box:                                                      # what looks for instructions from Augury
    seen, next = [], 0

    def check(self, now):
        self.seen.append(now)
        raise RuntimeError("pretend trouble")


e = app.Engine({"idle_return_s": 15, "bomber_on": True, "bomb_by_drones": False, "star_farm_on": True, "star_farm": "Gemini"})
g = Pretend()
made = []
navigate.Nav = lambda ptr, top, L, stop, name: made.append(stop) or g
e.ptr.release = lambda: None
idle = [100.0]
e.idle_for = lambda now: idle[0]
assert e.bomber_active() and e.star_farming()

e.farm.set_tasks([T("ore", 9e9, "Lapis", 43, "auto", "plenty"), T("vein", 9e9, "Beach Veins", 50, "rainbow"), T("gold", 9e12)])
e.farm.switch(True)
assert not e.star_farming() and not e.bomber_active()          # the list decides now
e.running = True
assert not e.farm_list(1000.0, 1, None) and not made           # a test copy never taps
app.TESTING = False
e.running = False
assert not e.farm_list(1000.0, 1, None) and not made           # paused
e.running, idle[0] = True, 3.0
assert not e.farm_list(1000.0, 1, None) and not made           # you're using the game
idle[0] = 100.0
assert e.farm_list(1000.0, 1, None) and e.farm.ready and (g.fl, g.auto) == (43, "plenty")
assert not e.bomber_active()                                   # autobombing: no floor bomber
idle[0] = 1.0
e.farm_list(1005.0, 1, None)
assert not e.farm.ready                                        # you used the game: confirm it all again
idle[0] = 100.0
e.farm.skip()
assert not e.bomber_active()                                   # rainbow task, but the autobomb isn't confirmed off yet
e.farm_list(1010.0, 1, None)
assert g.auto is None and g.fl == 50 and g.drones == "g_rainbow" and e.bomber_active()
look = {"auto": False, "drones": "g_rainbow"}                  # you're moving the mouse over the game (Parsec):
app.readers.autobomb_on = lambda img, L: look["auto"]          # the buttons in the picture decide
app.readers.drone_mode = lambda img, L: look["drones"]
idle[0], uses = 1.0, g.uses
for look["auto"], look["drones"], want in ((False, "g_rainbow", True), (True, "g_rainbow", False), (None, "g_rainbow", False),
                                           (False, "rainbow", False), (False, None, False), (False, "g_rainbow", True)):
    assert not e.farm_list(1012.0, 1, None, "picture") and e.bomber_active() == want, (look, want)
assert g.uses == uses and not e.farm.ready                     # nothing tapped; the list itself still waits for you
idle[0] = 100.0
assert e.farm_list(1014.0, 1, None, "picture") and e.farm.ready and e.bomber_active()
e.farm.skip()
e.farm_list(1020.0, 1, None)
assert not e.bomber_active()                                   # no bombing
idle[0], look["auto"], look["drones"] = 1.0, False, "g_rainbow"
e.farm_list(1021.0, 1, None, "picture")
assert not e.bomber_active()                                   # not a rainbow task, whatever the buttons show
idle[0] = 100.0
assert e.farm_list(1025.0, 1, None) and e.farm.ready           # you're away: set up again


class Took(Pretend):
    def top_bar(self, k):
        raise navigate.Stop


g = Took()
assert e.farm_list(1030.0, 1, None) and not e.farm.ready       # you took over midway
e.farm.switch(False)
assert e.bomber_active() and e.star_farming()                  # your own switches are back in charge
e.inbox, e.log = Box(), lambda text: None
e.read_inbox(1040.0)
assert e.inbox.seen == [1040.0] and e.inbox.next == 1340.0     # trouble there never stops the helper
app.TESTING = True
e.read_inbox(1041.0)
assert e.inbox.seen == [1040.0]                                # a test copy leaves the instructions alone
assert not os.path.exists(farming.FILE)
app.TESTING = True
print("the list inside the helper: all right")
