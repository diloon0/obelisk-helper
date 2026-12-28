"""Kaitlin's button: two clicks, then save -> close the game -> leave the waiting program behind -> close the helper, whatever
fails on the way. Nothing real is touched. python tests/test_pink.py"""
import json, os, sys, tempfile, time
import tkinter as tk
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp()
import farming      # noqa: E402
farming.FILE = os.path.join(TMP, "farm_tasks.json")
import app, keepgame, navigate, waiting      # noqa: E402
real_sleep, real_quit = time.sleep, keepgame.quit_player
app.SETTINGS, waiting.STATE = os.path.join(TMP, "settings.json"), os.path.join(TMP, "closed.json")
app.Engine.start = lambda self: None
app.save_settings = lambda s: None

# ---- the game's window: asked to close like its X does, once more halfway, never forced
asked, n = [], [0]


def there(after):
    def f(top):
        n[0] += 1
        return n[0] <= after
    return f


assert keepgame.close(7, there(5), asked.append, lambda s: None) and asked == [7]
asked.clear(); n[0] = 0
assert not keepgame.close(7, there(10 ** 9), asked.append, lambda s: None) and asked == [7, 7]

# ---- the engine's part, in order
did = []
e = app.Engine({"stars_on": False, "keep_game_open": True})
app.ec.find_windows = lambda: (11, 12)
app.ec.capture = lambda top: "img"
app.ec.find_canvas = lambda img: (369, 45, 2.04)
app.keepgame.restore = lambda top: False
app.keepgame.close = lambda top, there: did.append("close") or True
app.keepgame.quit_player = lambda: did.append("quit") or True
app.time.sleep = lambda s: None
result = [("done", 90000.0, True)]


class Nav:
    def __init__(self, ptr, top, L, stop, what):
        self.stop = stop

    def upload(self):
        did.append("upload")
        if isinstance(result[0], Exception):
            raise result[0]
        return result[0]

    def home(self):
        did.append("home")


app.navigate.Nav = Nav


def leave():
    did.clear()
    e.leave()
    ev = []
    while not e.events.empty():
        ev.append(e.events.get())
    return [x for x in ev if x[0] == "left"], [x[1] for x in ev if x[0] == "log"]


assert leave()[0] == [("left", "done", True, True)] and did == ["upload", "home", "close", "quit", "quit"]
result[0] = ("unread", None, None); assert leave()[0] == [("left", "unread", None, True)] and did[-3:] == ["close", "quit", "quit"]
result[0] = ("done", 1.0, False); assert leave()[0][0][2] is False
result[0] = navigate.Stop(); assert leave()[0] == [("left", "late", None, True)] and did[-3:] == ["close", "quit", "quit"]
result[0] = RuntimeError("x"); assert leave()[0] == [("left", "error", None, True)] and did[-3:] == ["close", "quit", "quit"]
e.savecheck.held = True                                           # maybe the wrong save: never uploaded
assert leave()[0] == [("left", "other save", None, True)] and did == ["close", "quit", "quit"]
e.savecheck.held = False
app.keepgame.close = lambda top, there: 1 / 0
assert leave()[0][0][3] is False
app.ec.find_windows = lambda: (None, None)
assert leave()[0] == [("left", "no game", None, True)] and did == ["quit", "quit"]       # it may be on its way up
up, asked = [["it"]], []
assert real_quit(lambda: up[0], lambda f: (asked.append(f), up.__setitem__(0, []))) and asked == [["it"]]
assert not real_quit(lambda: ["it"], lambda f: None) and real_quit(lambda: [], lambda f: 1 / 0)

# ---- once it's asked for, the engine does nothing else, and doesn't open the game again
ticks = []
e.tick = lambda now: ticks.append(now)
e.leave = lambda: ticks.append("leave")
e.worklock = e.phone.publish = lambda *a: None
app.replay.start_obs = lambda: None
e.TICK_PERIOD = 0
naps = [0]
time.sleep = real_sleep


def nap(s):
    naps[0] += 1
    if naps[0] == 3:
        e.leaving = "asked"
    if naps[0] == 8:
        e.stop_flag = True


app.time = type("T", (), {"time": staticmethod(time.time), "sleep": staticmethod(nap), "perf_counter": staticmethod(time.perf_counter)})
e.run()
assert ticks.count("leave") == 1 and ticks[-1] == "leave" and len(ticks) == 3, ticks
app.time = time

# ---- the button
root = tk.Tk(); root.withdraw()
a = app.App(root); root.update()
top = a.pink.master.pack_slaves()
assert top[0] is a.pink and a.pink.cget("text") == "Kaitlin has permission to click this button to close the game and the helper"
after = []
root.after = lambda ms, f=None, *x: after.append((ms, f)) or "id"
started = []
a.start_waiting, a.on_close = lambda: started.append(1), lambda: started.append("closed")
a.pink.invoke()
assert a.pink.cget("text") == "Click again to confirm" and after[-1][0] == 10000 and not a.engine.leaving
a.pink.invoke(); assert not a.engine.leaving                      # a double-click isn't a yes
a.pink_t -= 1; after[-1][1]()                                     # (another click's time-out: not this one's)
assert a.pink_state == "sure?"
a.pink_back(a.pink_t); assert a.pink_state == "" and a.pink.cget("text") == a.PINK_TEXT
a.pink.invoke(); a.pink_t -= 1; a.pink.invoke()
assert not a.engine.leaving and a.pink_state == ""                # a test copy never closes the game
app.TESTING = False
a.log = lambda *x, **k: None
a.pink.invoke(); a.pink_t -= 1; a.pink.invoke()
assert a.engine.leaving == "asked" and str(a.pink.cget("state")) == "disabled" and not started
a.handle_event(("leaving", "Closing the game…")); assert a.pink.cget("text") == "Closing the game…"
a.handle_event(("left", "done", True, True))
assert started == [1, "closed"]
d = json.load(open(waiting.STATE)); assert d["save"] == "done" and d["gone"] and abs(d["t"] - time.time()) < 5
after[-1][1]() if after[-1][0] == 75000 else [f() for ms, f in after if ms == 75000]
assert started == [1, "closed"]                                   # the emergency exit does nothing any more
app.TESTING = True
print("pink: all fine", flush=True)
os._exit(0)
