"""Contracts on real pictures: the number isn't believed while Auto Complete is still taking the bars, and the red up-arrow
is only pressed on the contract meant. Nothing tapped or written.   python tests/test_contracts.py [folder of menu pictures]"""
import os, sys, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "hits", "menu_pictures")
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import numpy as np      # noqa: E402
import event_collector as ec, navigate, readers, steps      # noqa: E402

pics = {k: cv2.imread(os.path.join(PICS, n + ".png")) for k, n in (
    ("full 593", "contracts@parsec3"), ("595", "contracts@parsec4"), ("600", "contracts@parsec5"), ("600 there", "contracts@parsec6"),
    ("full 617", "contracts@parsec8"), ("94% 617", "contracts@parsec7"), ("empty", "contracts"), ("empty 4K", "contracts@nearly_empty"))}
assert all(p is not None for p in pics.values()), "no pictures in " + PICS
L = ec.Layout(ec._find_mauve(pics["595"]))
pics["dimmed"] = pics["94% 617"].copy()                                                 # as under the game's "Free bomb" line
pics["dimmed"][180:215] = pics["dimmed"][180:215] * .4
L4 = ec.Layout(ec._find_mauve(pics["empty"]) or (369, 45, 2.041994750656168))
assert [readers.contract_full(pics[k], L) for k in ("full 593", "595", "600", "94% 617", "full 617")] == [True, False, False, False, True]
assert [readers.contract_full(pics[k], L4) for k in ("empty", "empty 4K")] == [False, False]
assert [readers.floor_banner(pics[k], L) for k in ("full 593", "595", "600", "600 there")] == [None, None, None, 5]

log, taps, script, t0 = [], [], [], [0.0]
steps.picture = lambda *a: None
steps.record = lambda proc, step, ok, *a: log.append((step, ok))


def look(h, read, boxes=None):
    time.sleep(0.008)
    ms = (time.perf_counter() - t0[0]) * 1000
    return read(pics[[n for at, n in script if ms >= at][-1]])


class Ptr:
    def tap(self, x, y):
        taps.append((x, y))
        script[:], t0[0] = after, time.perf_counter()


def nav(*frames):
    script[:], t0[0] = frames, time.perf_counter()
    taps.clear(); log.clear()
    n = navigate.Nav(Ptr(), 1, L, lambda: False, "test")
    n.go_to, n.home = lambda s: s, lambda: True
    n.floor = lambda go: listed.append(go) or go
    return n


ec.look, listed, after = look, [], []
c = nav((0, "full 593"), (130, "595")).contract(593)            # what the game did at 14:56:17
assert (c["number"], c["floor"], c["points"], c["auto"], c["need"], c["glance"]) == (595, 9, 7540, True, 99990000, False), c
t = time.perf_counter(); c = nav((0, "595")).contract(595)
assert c["glance"] and c["number"] == 595 and time.perf_counter() - t < 0.1, c          # still on it: one glance
assert nav((0, "595")).contract(593)["glance"] is False                                 # another contract: a proper look
t = time.perf_counter(); c = nav((0, "full 593")).contract(593)
assert c["number"] == 593 and time.perf_counter() - t < 1.9, c                          # full, yet nothing happens: say so in the end

c = nav((0, "dimmed")).contract(617, True)                                              # the "Free bomb" line drifts by
assert c["glance"] and c["number"] == 617 and not c["floor"]
n = nav((0, "full 617"))                                                                # it filled up while open: opened anew
shut = []
n.home = lambda: shut.append(1) or script.__setitem__(slice(None), [(0, "full 593"), (130, "595")]) or t0.__setitem__(0, time.perf_counter()) or True
c = n.contract(617, True)
assert shut == [1] and c["number"] == 595 and not c["glance"], c

after = [(0, "600"), (90, "600 there")]
assert nav((0, "600")).follow(600, 5) and len(taps) == 1 and not listed and log == [("contract up-arrow", True)]
x, y = L.pt(1085.7, 325)
assert abs(taps[0][0] - x) < 6 and abs(taps[0][1] - y) < 6, (taps, x, y)
after = [(0, "600")]                                                                    # no sign: the floor list decides
assert nav((0, "600")).follow(600, 5) and len(taps) == 1 and listed == [5]
listed.clear()
assert nav((0, "600")).follow(601, 7) and not taps and listed == [7]                    # another contract showing: not tapped
# that line reaches the game's top bar, which tells where the game is: the place stays, unless it's really another one
want = (259, 36, pics["595"].shape)
bar = pics["595"].copy()
assert ec.find_canvas(bar)[:2] == want[:2]
for y in (36, 40, 56):
    for x0, x1 in ((1180, 2365), (1500, 2365), (600, 2365)):
        im = bar.copy(); im[y - 20:y + 14, x0:x1] = im[y - 20:y + 14, x0:x1] * .45
        cv = ec.find_canvas(im)
        assert cv and cv[:2] == want[:2] and abs(cv[2] - L.s) < 1e-6, (y, x0, cv)
moved = np.roll(bar, 30, axis=0); moved[:30] = 0
assert ec.find_canvas(moved)[1] == 36                                                   # just now: not believed yet
ec._last_canvas[0] = (*ec._last_canvas[0][:2], time.time() - 6)
assert ec.find_canvas(moved)[1] == 66 and ec.find_canvas(pics["empty"])[1] != 66        # it lasted; another window size counts at once
print("contracts: all right")
