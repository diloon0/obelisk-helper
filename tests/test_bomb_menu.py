"""Farming's switches are in the mine's bomb menu, which is closed after every start of the game (Dec 28): it's opened first,
by its own button only, and only when it's closed. No bomb is selected then either: one is. Pretend game made of real pictures, nothing written.
python tests/test_bomb_menu.py [folder of menu pictures]"""
import os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "hits", "menu_pictures")
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import bombs, navigate, readers, steps      # noqa: E402
import event_collector as ec      # noqa: E402

P = {k: cv2.imread(os.path.join(PICS, f + ".png")) for k, f in
     {"closed": "event@bombs_closed", "none": "event@bombs_none", "open": "home@drones_off", "covered": "store"}.items()}
at = {k: ec.Layout(ec._find_mauve(im) or (369, 45, 2.041994750656168)) for k, im in P.items()}
steps.record, steps.picture = lambda *a: None, lambda *a, **k: None
now, taps, deaf = ["closed"], [], [0]


AFTER = {"closed": "none", "none": "open"}


class Hand:
    def tap(self, x, y):
        L = at[now[0]]
        if now[0] == "closed":
            x0, y0, x1, y1 = L.box(bombs.MENU_BTN_AREA)
        else:                                                   # only ever a bomb's own slot, never Fire
            (a, b), r = L.pt(*readers.BOMB_SLOTS["veinmorpher"]), 20 * L.s
            x0, y0, x1, y1 = a - r, b - r, a + r, b + r
        assert now[0] in ("closed", "none") and x0 < x < x1 and y0 < y < y1, (now, x, y)      # nothing else may be touched here
        taps.append((x, y))
        if deaf[0]:
            deaf[0] -= 1
        else:
            now[0] = AFTER[now[0]]


for k in P:
    got = bombs.menu_button(P[k], at[k])[1]
    assert got == {"none": "open", "covered": got}.get(k, k), (k, got)
n = navigate.Nav(None, None, at["closed"], lambda: False, "test")
n.home, n.ptr = lambda: True, Hand()


def look(h, read, boxes=None):
    n.L = at[now[0]]
    return read(P[now[0]])


ec.look = look
for job, more in ((lambda: n.set_paused("drones", False), 0), (lambda: n.set_paused("chain bombs", False), 0), (lambda: n.set_drones("off"), 0),
                  (lambda: n.set_autobomb(None), 1)):              # (only the autobomb needs a selected bomb)
    for start, ignored, want in (("closed", 0, 1 + more), ("closed", 1, 2 + more), ("none", 0, more), ("open", 0, 0)):
        now[0], deaf[0] = start, ignored                         # opened; a tap the game ignores; nothing selected; all fine already
        taps.clear()
        assert job() is True and len(taps) == want, (start, taps)
now[0] = "closed"; deaf[0] = 99; taps.clear()                   # it won't open: says so, a few taps at most
assert not n.set_paused("drones", False) and 1 <= len(taps) <= 3 * navigate.TRIES, taps
x, y = bombs.menu_button(P["closed"], at["closed"])[0]          # and the spot it taps is the middle of the button
assert max(abs(taps[0][0] - x), abs(taps[0][1] - y)) < 6, (taps[0], x, y)
print("the bomb menu: all right")
