"""Contracts on real pictures: the number isn't believed while Auto Complete is still taking the bars, and the red up-arrow
is only pressed on the contract meant. Nothing tapped or written.   python tests/test_contracts.py [folder of menu pictures]"""
import os, sys, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "hits", "menu_pictures")
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import event_collector as ec, navigate, readers, steps      # noqa: E402

pics = {k: cv2.imread(os.path.join(PICS, n + ".png")) for k, n in (
    ("full 593", "contracts@parsec3"), ("595", "contracts@parsec4"), ("600", "contracts@parsec5"), ("600 there", "contracts@parsec6"),
    ("empty", "contracts"), ("empty 4K", "contracts@nearly_empty"))}
assert all(p is not None for p in pics.values()), "no pictures in " + PICS
L = ec.Layout(ec._find_mauve(pics["595"]))
L4 = ec.Layout(ec._find_mauve(pics["empty"]) or (369, 45, 2.041994750656168))
assert [readers.contract_full(pics[k], L) for k in ("full 593", "595", "600")] == [True, False, False]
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
    n.go_to = lambda s: s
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

after = [(0, "600"), (90, "600 there")]
assert nav((0, "600")).follow(600, 5) and len(taps) == 1 and not listed and log == [("contract up-arrow", True)]
x, y = L.pt(1085.7, 325)
assert abs(taps[0][0] - x) < 6 and abs(taps[0][1] - y) < 6, (taps, x, y)
after = [(0, "600")]                                                                    # no sign: the floor list decides
assert nav((0, "600")).follow(600, 5) and len(taps) == 1 and listed == [5]
listed.clear()
assert nav((0, "600")).follow(601, 7) and not taps and listed == [7]                    # another contract showing: not tapped
print("contracts: all right")
