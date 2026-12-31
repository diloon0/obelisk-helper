"""The stats export with a pretend game (three real pictures of it) and a clipboard of its own: yours isn't touched, nothing is
tapped, and files go to a scratch folder. python tests/test_stat_export.py"""
import ctypes, datetime, json, os, sys, tempfile, time
from ctypes import wintypes as wt
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], "--no-lock"]
sys.path.insert(0, HERE)
u = ctypes.WinDLL("user32", use_last_error=True)
u.CreateWindowStationW.restype, u.CreateWindowStationW.argtypes = wt.HANDLE, [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID]
u.CreateDesktopW.restype, u.CreateDesktopW.argtypes = wt.HANDLE, [wt.LPCWSTR, wt.LPVOID, wt.LPVOID, wt.DWORD, wt.DWORD, wt.LPVOID]
u.SetProcessWindowStation.argtypes = u.SetThreadDesktop.argtypes = [wt.HANDLE]
st = u.CreateWindowStationW(None, 0, 0x10000000, None)                      # a window station has its own clipboard
assert st and u.SetProcessWindowStation(st), ctypes.get_last_error()
dk = u.CreateDesktopW("test", None, None, 0, 0x10000000, None)
assert dk and u.SetThreadDesktop(dk), ctypes.get_last_error()
import clipboard as cb      # noqa: E402
import cv2                  # noqa: E402
import event_collector as ec, logview, menus, navigate, statexport as se, steps      # noqa: E402

u.GetProcessWindowStation.restype, u.GetUserObjectInformationW.argtypes = wt.HANDLE, [wt.HANDLE, ctypes.c_int, wt.LPVOID, wt.DWORD, wt.LPVOID]
name = ctypes.create_unicode_buffer(200)
assert u.GetUserObjectInformationW(u.GetProcessWindowStation(), 2, name, 400, None) and name.value.startswith("Service-"), name.value      # not WinSta0
with cb._Open():
    u.EmptyClipboard()                     # (left by the last run)
assert cb.take() == [] and cb.text() is None
steps.record = lambda *a, **k: None
pictured = []
steps.picture = lambda top, why, every=0: pictured.append(why)


def put(forms):
    with cb._Open():
        u.EmptyClipboard()
    if forms:
        with cb._Open():
            u.EmptyClipboard()
            for f, b in forms:
                h = cb.k.GlobalAlloc(2, len(b)); p = cb.k.GlobalLock(h); ctypes.memmove(p, b, len(b)); cb.k.GlobalUnlock(h)
                assert cb.u.SetClipboardData(f, h)


def words(t):
    return [(cb.TEXT, (t + "\0").encode("utf-16-le"))]


# --- the clipboard: text, a picture, copied files, several forms at once, nothing at all
html = u.RegisterClipboardFormatW("HTML Format")
for forms in (words("hello ü €"), [(8, bytes(range(256)) * 200)], [(15, b"\x14" + b"\0" * 19 + "C:\\a.txt\0\0".encode("utf-16-le"))],
              words("both") + [(html, b"<b>both</b>")], []):
    put(forms); was = cb.take(); assert was is not None and all((f, b) in [(g, c[:len(b)]) for g, c in was] for f, b in forms), forms
    put(words("the game's")); assert not cb.give(was, "something else") and cb.text() == "the game's"
    assert cb.give(was, "the game's"); now = dict(cb.take())
    assert all(now[f][:len(b)] == b for f, b in forms) and (forms or not now), (forms, now)
print("clipboard: all right")

# --- the errand
P = {n: cv2.imread(os.path.join(HERE, "tests", f"stats_{n}.png")) for n in ("home", "end", "asks")}
L = ec.Layout(ec._find_mauve(P["end"]))
P["top"] = P["end"].copy(); a, b, c, d = L.box((1000, 690, 1130, 760)); P["top"][b:d, a:c] = 32
P["other"] = P["home"] * 0


def export(at=None, **more):
    return json.dumps({"time": (at or time.time()) / 86400 + 25569, "stats": {f"s{i}": i * 1.5 for i in range(300)}, "version": "v2", **more})


class Game:
    """`lost`: which taps on Export it doesn't notice (0 = the first); `gives`: what it copies ("" = nothing)."""
    def __init__(self, lost=(), gives=None, length=27):
        self.at, self.y, self.taps, self.lost, self.gives, self.length, self.asks, self.n = "home", 0, [], lost, gives, length, 0.0, 0

    def img(self):
        return P["home"] if self.at == "home" else P["top"] if self.y < self.length else P["asks"] if self.asks else P["end"]

    def tap(self, x, y):
        near = lambda n: max(abs(p - q) for p, q in zip((x, y), L.pt(*menus.BUTTONS[n][0]))) < 5      # noqa: E731
        if self.at == "home" and near("stats"):
            self.taps.append("stats"); self.at, self.y = "stats", 0
        elif self.at == "stats" and near("menu_x"):
            self.taps.append("x"); self.at = "home"
        elif self.at == "stats" and near("stats_export") and self.y >= self.length:
            self.taps.append("export"); self.n += 1; assert FRONT[0] == 0
            if self.n - 1 in self.lost:
                pass
            elif not self.asks:
                self.asks = time.time()
            else:
                assert time.time() - self.asks > 0.7                                     # it must really have been orange
                self.asks = 0.0
                if self.gives != "":
                    put(words(self.gives or export()))
        else:
            raise AssertionError(f"a tap where nothing should be tapped: {x, y} on {self.at}")

    def wheel(self, x, y, n):
        assert self.at == "stats" and x > L.pt(848, 0)[0]
        self.y = max(0, self.y - n)


G = [None]
FRONT = ["your window"]                                                                   # (never the real one)
se.front.now, FRONT_OK = lambda: FRONT[0], [True]


def bring(h):
    if FRONT_OK[0]:
        FRONT[0] = h
    return FRONT[0] == h


se.front.bring = bring
ec.look = lambda top, fn, boxes=None: fn(G[0].img())
logs, stop = [], [False]


def run(game, x=None):
    G[0] = game
    t0 = time.time()
    x.step(t0, navigate.Nav(game, 0, L, lambda: stop[0], "stats export"))
    assert FRONT[0] == "your window"
    return time.time() - t0


assert menus.showing(P["home"], L) == "home" or menus.SCREENS["home"].ok(P["home"], L)
assert all(menus.showing(P[k], L, [n for n in menus.SCREENS if n != "mine"]) == "stats" for k in ("end", "asks", "top"))
assert not menus.BUTTONS["stats_export"][1].ok(P["asks"], L) and not menus.BUTTONS["stats_confirm"][1].ok(P["end"], L) and not menus.BUTTONS["stats_export"][1].ok(P["top"], L)
where = os.path.join(tempfile.mkdtemp(), "exports")
memo = os.path.join(tempfile.mkdtemp(), "memo.json")
x = se.StatExport(logs.append, where, memo); assert x.due(time.time())                          # none yet: at once
put(words("mine")); g = Game(); s = run(g, x)
assert g.taps == ["stats", "export", "export", "x"] and g.at == "home" and cb.text() == "mine", (g.taps, cb.text())
f, = os.listdir(where); lines = open(os.path.join(where, f), newline="", encoding="utf-8").read().split("\r\n")
assert lines[0] + ".txt" == f and lines[1] == "-" * 61 and len(json.loads(lines[2])["stats"]) == 300 and len(lines) == 3 and "saved 300 stats" in logs[-1]
assert not x.due(time.time()) and not x.due(time.time() + 7.9 * 3600) and x.due(time.time() + 8.1 * 3600)
y = se.StatExport(logs.append, where, memo); assert not y.due(time.time() + 7.9 * 3600) and y.due(time.time() + 8.1 * 3600)      # after a restart, too
print(f"one export: all right ({s:.1f} s)")

for lost in ((0,), (1,)):                                                                 # a tap that got lost
    g = Game(lost); n = len(logs); run(g, x); assert "saved" in logs[-1] and len(logs) == n + 1 and cb.text() == "mine" and g.taps.count("export") == 3
g = Game(range(9)); run(g, x); assert g.taps.count("export") == 3 and "didn't react" in logs[-1] and "10 minutes" in logs[-1]
x.failing = False
g = Game(gives=""); run(g, x)                                                              # the button that does nothing
assert g.taps == ["stats", "export", "export", "x"] and cb.text() == "mine" and x.want is True and "didn't" not in logs[-1].split("react")[-1], logs[-1]
T = time.time(); x.restarted(T); x.reopened(T); assert not x.due(T + 29) and x.due(T + 31) and x.failing
run(Game(), x); assert "saved" in logs[-1] and not x.failing and (x.tried, len(x.restarts)) == (False, 1)
run(Game(gives=""), x); assert x.want; x.restarted(T)
x = se.StatExport(logs.append, where, memo); assert (x.tried, len(x.restarts)) == (True, 2)                              # also after the helper was restarted
x.tried = False; assert x.may_restart(T) and x.may_restart(T + 86401) and x.restarts == []
x.restarts = [T] * 3; run(Game(gives=""), x)                                                                               # three in a day: no more
assert not x.want and "didn't pass" in logs[-1] and "2 hours" in logs[-1] and logview.Picker().shows(logs[-1], "", 0) and not x.due(time.time() + 7000) and x.due(time.time() + 7300)
run(Game(gives=""), x); assert "still no luck" in logs[-1] and not logview.Picker().shows(logs[-1], "", 0)
x.restarts, x.tried = [T], True; run(Game(gives=""), x); assert not x.want and not x.tried and "8 hours" in logs[-1]      # nothing helps: let it be
x.reopened(T); assert x.due(T + 31); run(Game(), x); assert "saved" in logs[-1] and not x.failing
x.reopened(T); assert not x.due(T + 31); assert not logview.Picker().shows(logs[-1], "", 0)
run(Game(gives=export(time.time() - 2 * 86400)), x); assert "wrong time" in logs[-1] and cb.text() == "mine"
x.restarts = [T] * 3
g = Game(gives="something you copied"); run(g, x); assert cb.text() == "something you copied" and "didn't pass" in logs[-1]      # never undone
g = Game(length=999); run(g, x); assert g.taps == ["stats", "x"] and "couldn't find" in logs[-1] and pictured[-1] == "no_export_button"
print("things that go wrong: all right")

take, cb.take = cb.take, lambda: None                                                     # the clipboard can't be remembered: not tapped
g = Game(); run(g, x); assert g.taps == ["stats", "export", "x"] and "10 minutes" in logs[-1]; cb.take = take
g = Game(); put(words("mine")); tap = g.tap


def tap_and_look(px, py):                                                                 # you open the game right after the tap
    tap(px, py); stop[0] = g.taps.count("export") == 2


g.tap = tap_and_look
try:
    run(g, x); raise SystemExit("should have stopped")
except navigate.Stop:
    assert cb.text() == "mine" and g.at == "stats" and FRONT[0] == "your window"
stop[0], FRONT_OK[0] = False, False; g = Game(); run(g, x); assert not g.taps and "30 minutes" in logs[-1] and not logview.Picker().shows(logs[-1], "", 0)
w = ec.ClickWatch(); w.top, w._front, w._input_age = 5, lambda: 5, lambda: 0.1              # the helper's own empty mouse event isn't you
se.front.last_input, se.front.own = lambda: 1000, 1000; assert not w.touching()
se.front.last_input = lambda: 1016; assert w.touching()
assert se.newest(where) > 0 and se.newest("no such folder") == 0
ticks = [0]; k32 = ctypes.windll.kernel32
real = k32.GetTickCount() - 400_000                                                       # you left 400 s ago, the helper sent something since
se.front.yours, se.front.own, se.front.last_input = real, real + 390_000, lambda: real + 390_000; assert 399 < se.front.away() < 402
se.front.last_input = lambda: real + 398_000; assert se.front.away() < 4                  # and now you're back

# --- the restart itself, inside the helper: nothing is really closed, started or saved
import app, farming, keepgame, phone, todo      # noqa: E402
farming.FILE = todo.FILE = os.path.join(tempfile.mkdtemp(), "never.json")
did, there, away, saved = [], [True], [900], ["done"]
app.time = type("T", (), {**{k: getattr(time, k) for k in ("time", "perf_counter", "strftime", "localtime")}, "sleep": staticmethod(lambda s: None)})
app.ec.find_windows = lambda: ("top", "child") if there[0] else ("this chat about the game", None)
keepgame.close = lambda top, still: (did.append("close"), there.__setitem__(0, False), not still(top))[2]
keepgame.quit_player = lambda: did.append("quit") or True
keepgame.start_game = lambda: did.append("start")
app.front.away, app.front.now, app.front.bring = lambda: away[0], lambda: "your window", lambda h: did.append(h) or True
s = {"keep_game_open": False}
for want in (["save", "close", "quit", "start"],):
    e = app.Engine(s); e.stats = se.StatExport(logs.append, where, memo); e.cloud_save = lambda top, until: (did.append("save") or saved[0], True)
    did.clear(); there[0] = True; e.stats.restarts, e.stats.want = [], True; e.restart_for_stats("top")
    assert did == want and not e.stats.want and e.stats.tried and e.game_gone and e.keeper.starts == 1 and e.restart_yours == "your window", did
    assert "back after 1 start" in e.keeper.seen(time.time()) and e.restart_until > time.time() + 1700
for saved[0], away[0], want, word in (("older", 900, ["save"], "left the game open"), ("done", 3, ["save"], "you're back"),       # wrong save, or you came back: it stays open
                                      ("unread", 900, ["save", "close", "quit", "start"], "")):
    did.clear(); there[0] = True; e.stats.want = True; e.restart_for_stats("top")
    line = [ev[1] for ev in list(e.events.queue) if ev[0] == "log"][-1]
    assert did == want and word in line and not e.stats.due(time.time()) and logview.Picker().shows(line, "", 0), (did, line)
im = cv2.imread(os.path.join(HERE, "tests", "play_times_1540.png")); L2 = ec.Layout(ec._find_mauve(im))      # the play times in a small window
assert [app.readers.played(im, L2, k) for k in ("cloud", "local")] == [(37 * 24 + 2) * 3600 + m * 60 + s for m, s in ((38, 12), (39, 36))]

# --- the game opens with its Offline Gains window: Confirm, once the gems behind it are your save's
import hud, offline, savecheck      # noqa: E402
gain, home = cv2.imread(os.path.join(HERE, "tests", "offline_gains.png")), P["home"]
gained = cv2.imread(os.path.join(HERE, "tests", "offline_gained.png"))                                      # and the page after it: Close
assert [offline.showing(im)[1] for im in (gain, gained, P["home"], P["end"], P["asks"])] == ["offline_confirm", "offline_close", "", "", ""]
assert offline.gems(gain, offline.showing(gain)[0], hud.Digits()) == 21715
for ref, tapped, word in ((21700, 2, "21,715 gems"), (None, 2, "21,715 gems"), (400000, 0, "different save"), (21700, 0, "")):
    app.TESTING = True; e = app.Engine(s); app.TESTING = False                             # (built as a test copy: it writes nothing)
    e.stats = se.StatExport(logs.append, where, memo); e.running, e.savecheck = True, savecheck.SaveCheck(ref); e.savecheck.arm(0, True)
    shot, taps, busy = [gain], [], word == ""
    e.clicks.touching = lambda: busy
    e.ptr.tap = lambda x, y: (taps.append((x, y)), shot.__setitem__(0, gained if shot[0] is gain else home))
    ec.look = app.ec.look = lambda top, fn, boxes=None: fn(shot[0])
    for now in (100.0, 100.5, 101.2, 102.4, 103.6, 105.0):
        e.offline_gains(now, "top", shot[0])
    said = " ".join(ev[1] for ev in list(e.events.queue) if ev[0] == "log")
    assert len(taps) == tapped and (word in said or "fresh save" in said and not e.running) and (busy or tapped or e.savecheck.held), (ref, taps, said)
    assert not taps or abs(taps[0][0] - 661) < 3 and abs(taps[0][1] - 1438) < 3, taps
for failing, back in ((True, 900), (False, 900), (True, 5)):                 # it ignores Confirm: once more from the start, if it was closed for the stats
    app.TESTING = True; e = app.Engine(s); app.TESTING = False; e.stats = se.StatExport(logs.append, where, memo)
    e.running, e.savecheck, e.stats.failing, e.stats.restarts = True, savecheck.SaveCheck(21700), failing, []; e.savecheck.arm(0, True)
    e.clicks.touching = lambda: False; away[0] = back; there[0] = True; did.clear(); app.ec.look = lambda top, fn, boxes=None: fn(gain)
    app.navigate.Nav.press = lambda self, *a, **k: False
    for i in range(140):
        if there[0]:
            e.offline_gains(100.0 + i, "top", gain)
    assert did == (["close", "quit", "start"] if failing and back > 5 else []) and (e.gains_failed > 2) == (not did), did
print("the stats export: all right")
