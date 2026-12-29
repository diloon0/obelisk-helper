"""Buying from a lootbug's popup: only the two wanted offers, also when the loot's messages fly over the buttons.
Real pictures (Dec 29, Augury), pretend taps; nothing is written. python tests/test_lootbug_buy.py"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import app, chores, event_collector as ec, farming      # noqa: E402
app.HITS = tempfile.mkdtemp(); farming.FILE = os.path.join(app.HITS, "farm_tasks.json")

L = ec.Layout((156, 45, 1.4698))
PIC = {n: cv2.imread(os.path.join(HERE, "tests", f"lootbug_{n}.png")) for n in ("one", "two", "none", "covered")}
GAME, BOMB = "Game Speed 2x", "Bomb Recharge 10x"

# --- one look
assert [o[0] for o in chores.lootbug_offers(PIC["one"], L)[0]] == [GAME] and chores.lootbug_offers(PIC["one"], L)[1:] == ([], True)
assert {o[0] for o in chores.lootbug_offers(PIC["two"], L)[0]} == {GAME, BOMB}
assert chores.lootbug_offers(PIC["none"], L) == ([], [], True)
assert chores.lootbug_offers(PIC["covered"], L) == ([], [GAME], False)
BUTTON = {"one": {GAME: chores.lootbug_offers(PIC["one"], L)[0][0][1]}, "two": dict(chores.lootbug_offers(PIC["two"], L)[0])}


def without(pic, name):
    """The popup once that offer is bought: its row is gone."""
    img = PIC[pic].copy(); y = BUTTON[pic][name][1]
    img[y - 34:y + 34, 300:980] = img[960 - 30, 600]
    return img


clock, taps, logs = [1000.0], [], []
app.time = type("T", (), {"time": staticmethod(lambda: clock[0]), "sleep": staticmethod(lambda s: clock.__setitem__(0, clock[0] + s)),
                          **{k: staticmethod(getattr(app.time, k)) for k in ("strftime", "localtime", "perf_counter")}})
e = app.Engine({"lootbug_shot": False})
e.log = logs.append
e.ptr.tap = lambda x, y: taps.append((clock[0], x, y))
took = [False]
e.took_over = lambda: took[0]


def popup(show):
    """show(seconds since it opened, taps so far) -> the picture"""
    t0 = clock[0]; taps.clear(); logs.clear()
    e._frame = lambda top: (clock.__setitem__(0, clock[0] + .1), (show(clock[0] - t0, len(taps)), L))[1]
    ok = e.buy_bug_offers(None)
    return ok, [t[1:] for t in taps], clock[0] - t0


# --- both incidents: covered when it looked, clear a second later
ok, t, s = popup(lambda t, n: without("one", GAME) if n else PIC["covered"] if t < 1.2 else PIC["one"])
assert ok and t == [BUTTON["one"][GAME]] and logs == [f"Lootbug: bought {GAME} (Buy All)."], (t, logs)
assert popup(lambda t, n: without("one", GAME) if n else PIC["one"])[1] == [BUTTON["one"][GAME]]
ok, t, s = popup(lambda t, n: PIC["none"]); assert ok and not t and not logs and s < .3, s              # nothing wanted: no waiting
# the message of what was just bought covers the next one
state = {}
first = min(BUTTON["two"].items(), key=lambda b: list(chores.BUG_BUY.values()).index(b[0]))[0]
other = ({GAME, BOMB} - {first}).pop()
both = without("two", first); y = BUTTON["two"][other][1]; both_done = both.copy(); both_done[y - 34:y + 34, 300:980] = both[930, 600]
hidden = both.copy(); hidden[640:800, 730:1000] = PIC["covered"][640:800, 730:1000]
ok, t, s = popup(lambda t, n: PIC["two"] if not n else both_done if n > 1 else hidden if clock[0] - taps[0][0] < 2 else both)
assert ok and t == [BUTTON["two"][first], BUTTON["two"][other]] and len(logs) == 2 and all("bought" in x for x in logs), (t, logs)
# it stays covered: nothing is tapped, and it says so
ok, t, s = popup(lambda t, n: PIC["covered"]); assert ok and not t and logs == [f"Lootbug: {GAME} is on offer, but its Buy All button can't be seen clearly - not bought."] and 4 <= s < 5, (logs, s)
# the tap was ignored: once only
ok, t, s = popup(lambda t, n: PIC["one"]); assert ok and len(t) == 1 and "didn't go through" in logs[0], logs
# the popup is gone after the tap, or you take over: stop
ok, t, s = popup(lambda t, n: PIC["one"] * 0 if n else PIC["one"]); assert not ok and len(t) == 1 and "popup changed" in logs[0]
took[0] = True; ok, t, s = popup(lambda t, n: PIC["one"]); assert not ok and not t
print("buying from lootbugs: all right")
