"""The Store's Freebie Pack: the button's other picture when the bank is full, and finding the row when the Store was left at its
bottom. Real pictures (Jan 1, Augury), pretend taps and wheel; nothing is written. python tests/test_store_freebie.py"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], "--no-lock"]
sys.path.insert(0, HERE)
import cv2, numpy as np      # noqa: E402
import app, chores, event_collector as ec, farming      # noqa: E402
app.HITS = tempfile.mkdtemp(); farming.FILE = os.path.join(app.HITS, "farm_tasks.json")

L = ec.Layout((156, 45, 1.4698))
BOTTOM = cv2.imread(os.path.join(HERE, "tests", "store_bottom.png"))
FULL = cv2.imread(os.path.join(HERE, "tests", "store_full.png"))      # the button with a full bank in its two sizes, behind a popup (darkened)

# --- the button
def button(pic):
    img = BOTTOM.copy(); img[1400:1520, 2180:2360] = pic
    return img
shop = chores.store_button(BOTTOM, L)
assert shop and abs(shop[0] - 2272) < 8 and abs(shop[1] - 1458) < 8, shop
for k in (0, 1):
    dark = FULL[120 * k:120 * k + 120]
    for pic in (dark, np.clip(dark * 4.03, 0, 255).astype(np.uint8)):
        p = chores.store_button(button(pic), L)
        assert p and abs(p[0] - shop[0]) < 12 and abs(p[1] - shop[1]) < 12, (k, p)
    assert chores.store_has_freebies(button(np.clip(dark * 4.03, 0, 255).astype(np.uint8)), L)
empty = BOTTOM.copy(); empty[1400:1520, 2180:2360] = BOTTOM[1480, 1800]
assert chores.store_button(empty, L) is None

# --- the list: a pretend Store that scrolls, beside a mine that never stands still
x0, y0, x1, y1 = L.box(chores.STORE_PANEL)
page = BOTTOM[y0:y1, x0:x1]; H = y1 - y0
long = np.vstack([np.roll(page, 200, 0), np.roll(page, 500, 0), np.roll(page, 90, 0), page])
label, claim, off = (chores.tpl(n, L.s) for n in ("freebie_label", "claim_btn", "claim_btn_off"))
ROW, LX = 900, 300                                                      # where the Freebie Pack is in the whole list
cy, cx = ROW + round(chores.CLAIM_OFFSET[1] * L.s), LX + round(chores.CLAIM_OFFSET[0] * L.s)
long[:, L.box(chores.STORE_STRIP)[0] - x0:] = chores.STORE_PURPLE       # its empty right edge
long[ROW - 30:ROW + 200] = chores.STORE_PURPLE
long[ROW:ROW + label.shape[0], LX:LX + label.shape[1]] = label
rng = np.random.default_rng(1)
clock, at, taps, logs, turns = [1000.0], [0], [], [], [0]
app.time = type("T", (), {"time": staticmethod(lambda: clock[0]), "sleep": staticmethod(lambda s: clock.__setitem__(0, clock[0] + s)),
                          **{k: staticmethod(getattr(app.time, k)) for k in ("strftime", "localtime", "perf_counter")}})
e = app.Engine({"freebie_every_min": 15})
e.log = logs.append
e.ptr.tap = lambda x, y: taps.append((x, y))
e.took_over = lambda: False
e.leave_event = e.feed_floor = lambda *a: None
e.back_to_mine = lambda *a: True
e._rest = lambda top, s: app.time.sleep(s)


def frame(top=None):
    img = BOTTOM.copy()
    img[250:1000, 200:1100] = cv2.resize(rng.integers(0, 255, (25, 30, 3), np.uint8), (900, 750), interpolation=cv2.INTER_NEAREST)
    view = long.copy()
    b = off if len(taps) > 1 else claim
    view[cy:cy + b.shape[0], cx:cx + b.shape[1]] = b
    img[y0:y1, x0:x1] = view[at[0]:at[0] + H]
    clock[0] += .1
    return img, L


def wheel(top, L, notches, at_=None):
    turns[0] += 1
    at[0] = min(max(at[0] - notches * 94, 0), len(long) - H)


e._frame, e.wheel = frame, wheel
for start in (len(long) - H, 0, 700, 2000, ROW - 30):
    at[0], turns[0] = start, 0; taps.clear(); logs.clear()
    e.claim_freebie(None, *frame())
    assert logs == ["Claimed the Store's Freebie Pack."] and len(taps) == 2, (start, logs, taps)
    print(f"from {start}: found after {turns[0]} turns of the wheel")
# no Freebie Pack anywhere: it gives up by itself, and taps nothing but the Store button
long[ROW - 30:ROW + 200] = chores.STORE_PURPLE; claim = off = claim[:1, :1]
at[0], turns[0] = len(long) - H, 0; taps.clear(); logs.clear()
e.claim_freebie(None, *frame())
assert len(taps) == 1 and "couldn't find the Freebie Pack" in logs[0] and turns[0] < 30, (taps, logs, turns)
print("the Store's freebie: all right")
