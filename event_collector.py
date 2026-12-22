"""Event Collector - auto-collects snowflakes and mines ore nodes in the
Idle Obelisk Miner seasonal (Christmas) event.

How it works
- Captures the game window (works while covered, not while minimized).
- Snowflakes: blobs of saturated cyan or gold in the event area. Clicked first.
- Ores: anything non-snow in the two ore columns of the playfield. Held down
  until the node disappears (mined), then the next one.
- Clicks are sent straight to the game window, so your real mouse is NOT moved
  and you can keep using your PC.

Safety
- Only clicks while the snowy event playfield is visible. Switch the right
  panel to another tab and it simply waits.
- Pauses for 3 s whenever you move your own mouse over the game window.
- F8 pauses / resumes. Never clicks the Player / enemy dropdown boxes.

Usage
  python event_collector.py             run
  python event_collector.py --dry-run   detect and log, but don't click
  python event_collector.py --verbose   log every action
"""
import ctypes, ctypes.wintypes as wt, sys, time, os, datetime, threading
import numpy as np
import cv2
import wgc
# OpenCV splits each image operation over every CPU thread (32 here). On a frame this size that
# cost ~78 ms of CPU for a 5 ms job, several times a second; 1 thread: ~14 ms of CPU, 15 ms wall
# (2 threads saved a few ms of wall time but cost more CPU overall).
cv2.setNumThreads(1)

# ---- layout, measured on a 1740x1080 window whose game canvas starts at (164, 63), 1524 px wide.
# Everything is scaled from the canvas, which the game anchors at its top-left.
REF_CX, REF_CY, REF_CW = 164, 63, 1524
# The game's Dec 9 update moved the "Seasonal (Christmas)" bar from under the playfield to above it,
# which pushed the wave line and the playfield down by 45 reference px (66 screen px at 125%).
FLAKE_REGION = (880, 200, 1680, 905)          # where snowflakes can drift
NO_CLICK = [(1062, 202, 1268, 258),            # "Player" dropdown box
            (1271, 202, 1478, 258),            # enemy dropdown box
            (1062, 262, 1478, 300),            # "Seasonal (Christmas)" bar and its dropdown button
            (1478, 770, 1545, 905)]            # "Auto" and snowball (n/10) buttons right of the playfield
ORE_COLS = [(1112, 1174), (1367, 1429)]        # x ranges of the two ore columns
ORE_Y = (340, 880)
SNOW_BOX = (1080, 345, 1465, 885)              # playfield interior, for the "is the event visible" check
SNOW_MIN = 0.45                                # fraction of SNOW_BOX that must look like snow

# ---- behaviour
LOOP_DELAY = 0.06
ORE_TIMEOUT = 30          # give up on a node after this many seconds of holding
ORE_SKIP = 60             # ...and leave it alone this long
USER_PAUSE = 3.0          # seconds to back off after you move your mouse over the game
PAUSE_KEY = 0x77          # F8

WINDOW_TITLE = "Idle Obelisk Miner"
HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "event_collector.log")
u, g, k = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.kernel32
u.SetProcessDPIAware()
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON = 0x200, 0x201, 0x202, 1
DRY = "--dry-run" in sys.argv
VERBOSE = "--verbose" in sys.argv


def log(msg, verbose_only=False):
    if verbose_only and not VERBOSE:
        return
    line = f"[{datetime.datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


# ---------------------------------------------------------------- window / capture
class BIH(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


def find_windows():
    """Returns (top-level window, CROSVM child that receives input) or (None, None)."""
    tops = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(h, _):
        # InternalGetWindowText reads the title without sending the window a message:
        # GetWindowTextLength/GetWindowText wait for a reply, so one hung window (or this
        # helper's own busy window) froze the helper for good (Dec 11: stuck here 90+ s).
        if not u.IsWindowVisible(h):
            return True
        b = ctypes.create_unicode_buffer(512)
        u.InternalGetWindowText(h, b, 512)
        if WINDOW_TITLE in b.value:
            tops.append(h)
        return True
    u.EnumWindows(cb, 0)
    if not tops:
        return None, None
    # Other windows can have the game's name in their title too (a browser tab on the game's wiki,
    # a folder): take the one that actually holds the game (its CROSVM child), wherever it is in
    # the stacking order - covered by other windows is fine.
    for top in tops:
        kids = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
        def ccb(h, _):
            c = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(h, c, 64)
            if c.value.startswith("CROSVM"):
                kids.append(h)
            return True
        u.EnumChildWindows(top, ccb, 0)
        if kids:
            return top, kids[0]
    return tops[0], None


_cap_local = threading.local()      # each thread reuses its own pixel buffer (a fresh 15 MB one cost ~5 ms)


last_way = [""]                 # how the last picture was taken: "smooth" (wgc) or "old" (PrintWindow)


def capture(h):
    """BGR numpy image of the whole window, or None. Taken with Windows Graphics Capture (wgc.py); the
    old PrintWindow way only when that has no fresh picture - it holds up the whole screen for ~46 ms
    each time (Dec 18: that was the lag the mouse had while the helper ran)."""
    r = wt.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    w, ht = r.right - r.left, r.bottom - r.top
    if w < 100 or ht < 100 or u.IsIconic(h):
        return None
    img = wgc.grab(h)
    if img is not None:
        last_way[0] = "smooth"
        return img
    last_way[0] = "old"
    # Dec 21 (desktop): when the display's scale (125 %) differs from the one Windows started the
    # helper with (100 %), the game draws itself 25 % bigger into PrintWindow's picture, which then
    # only held its top-left 80 % - the Store button and bomb menu were cut off. So let it draw at
    # its own scale into a bigger picture and shrink that back down. (k is 1 on the laptop.)
    out_w, out_h = w, ht
    try:
        kz = u.GetDpiForWindow(h) / max(1, u.GetDpiForSystem())
    except Exception:
        kz = 1.0
    if abs(kz - 1) > 0.01:
        w, ht = int(round(w * kz)), int(round(ht * kz))
    hdc = u.GetWindowDC(h)
    mdc = g.CreateCompatibleDC(hdc)
    bmp = g.CreateCompatibleBitmap(hdc, w, ht)
    g.SelectObject(mdc, bmp)
    try:
        if not u.PrintWindow(h, mdc, 2):
            return None
        bi = BIH(biSize=ctypes.sizeof(BIH), biWidth=w, biHeight=-ht, biPlanes=1, biBitCount=32)
        buf = getattr(_cap_local, "buf", None)
        if buf is None or len(buf) != w * ht * 4:
            buf = _cap_local.buf = ctypes.create_string_buffer(w * ht * 4)
        g.GetDIBits(mdc, bmp, 0, ht, buf, ctypes.byref(bi), 0)
        # BGRA -> BGR (a new array: the buffer is reused). cvtColor takes ~3 ms; numpy's [..., :3].copy()
        # took ~34 ms of CPU, the biggest single cost of every tick.
        img = cv2.cvtColor(np.frombuffer(buf, np.uint8).reshape(ht, w, 4), cv2.COLOR_BGRA2BGR)
        if (w, ht) != (out_w, out_h):
            img = cv2.resize(img, (out_w, out_h), interpolation=cv2.INTER_AREA)
        return img
    finally:
        g.DeleteObject(bmp); g.DeleteDC(mdc); u.ReleaseDC(h, hdc)


_canvas_y = [0]                 # row the top bar was on last time: checked first (it rarely moves)


_last_canvas = [None]          # (result, capture shape) of the last time the mauve bar was found


def find_canvas(bgr):
    """Game canvas by its mauve top bar -> (x0, y0, scale vs reference) or None.
    Some menus recolour that bar (the Stargazing menu turns it navy): then the last position is
    kept, as long as the capture is the same size and that row is still one solid bar."""
    cv = _find_mauve(bgr)
    if cv:
        _last_canvas[0] = (cv, bgr.shape)
        return cv
    last = _last_canvas[0]
    if last and last[1] == bgr.shape and _solid_bar(bgr, last[0]):
        return last[0]
    return None


def _solid_bar(bgr, cv):
    """Is the canvas's top row still one uniform colour across most of the canvas width?"""
    x0, y, s = cv
    row = bgr[y, x0:x0 + int(REF_CW * s)].astype(np.int16)
    if len(row) < 100:
        return False
    ref = np.median(row, axis=0)
    return (abs(row - ref).max(axis=1) < 12).mean() > 0.8


def _find_mauve(bgr):
    ys = range(0, min(250, bgr.shape[0]))
    if _canvas_y[0] in ys:
        y = _canvas_y[0]
        if y == 0 or not _mauve(bgr[y - 1]).sum() > 0.4 * bgr.shape[1]:   # still the first such row
            m = _mauve(bgr[y])
            if m.sum() > 0.4 * bgr.shape[1]:
                xs = np.where(m)[0]
                return int(xs.min()), y, (xs.max() - xs.min() + 1) / REF_CW
    for y in ys:
        row = bgr[y].astype(np.int16)
        m = (abs(row[:, 2] - 107) < 12) & (abs(row[:, 1] - 81) < 12) & (abs(row[:, 0] - 82) < 12)
        if m.sum() > 0.4 * bgr.shape[1]:
            xs = np.where(m)[0]
            _canvas_y[0] = y
            return int(xs.min()), y, (xs.max() - xs.min() + 1) / REF_CW
    return None


def _mauve(row):
    row = row.astype(np.int16)
    return (abs(row[:, 2] - 107) < 12) & (abs(row[:, 1] - 81) < 12) & (abs(row[:, 0] - 82) < 12)


class Layout:
    def __init__(self, cv):
        self.x0, self.y0, self.s = cv

    def pt(self, x, y):
        return int(round(self.x0 + (x - REF_CX) * self.s)), int(round(self.y0 + (y - REF_CY) * self.s))

    def box(self, b):
        return (*self.pt(b[0], b[1]), *self.pt(b[2], b[3]))


# ---------------------------------------------------------------- detection
def blobs(mask, min_area, max_area):
    n, _, st, cen = cv2.connectedComponentsWithStats(mask, connectivity=8)
    return [(int(cen[i][0]), int(cen[i][1]), int(st[i][4]), tuple(int(v) for v in st[i][:4]))
            for i in range(1, n) if min_area <= st[i][4] <= max_area]


def event_visible(hsv, L):
    x0, y0, x1, y1 = L.box(SNOW_BOX)
    f = hsv[y0:y1, x0:x1]
    if f.size == 0:
        return False
    h, s, v = f[..., 0], f[..., 1], f[..., 2]
    snow = (h >= 95) & (h <= 118) & (s >= 25) & (s <= 95) & (v >= 190)
    return snow.mean() >= SNOW_MIN


CORRUPT_MIN = 0.35


def corrupt_visible(hsv, L):
    """The event's Fight view in corruption mode (after wave 100): the same layout, but the snowy
    field is pink/purple. About 73% of SNOW_BOX is this pink there, 0% on every normal or Store screen."""
    x0, y0, x1, y1 = L.box(SNOW_BOX)
    f = hsv[y0:y1, x0:x1]
    if f.size == 0:
        return False
    h, s, v = f[..., 0], f[..., 1], f[..., 2]
    pink = (h >= 128) & (h <= 152) & (s >= 80) & (s <= 145) & (v >= 110)    # dims to ~150 during wave fades
    return pink.mean() >= CORRUPT_MIN


PURPLE_FLAKE_MAX_Y = 895    # reference y: the playfield's bottom edge (keeps taps clear of the tab buttons below)


def find_purple_flakes(hsv, L):
    """Corruption mode's snowflakes: lavender with a white core, drifting over the pink field, the
    panels and the purple background alike. The field itself is brighter and more saturated than
    the lavender, the background a different hue; the white core rules out the rest. (On 270
    recorded frames this found 116 flakes and nothing else inside FLAKE_REGION.)"""
    x0, y0, x1, y1 = L.box((FLAKE_REGION[0], FLAKE_REGION[1], FLAKE_REGION[2], PURPLE_FLAKE_MAX_Y))
    f = hsv[y0:y1, x0:x1]
    h, s, v = f[..., 0], f[..., 1], f[..., 2]
    # (masks by cv2.inRange - inclusive at both ends, 255 -> 1 with "& 1" - several times faster than
    # chained numpy comparisons over the whole region)
    lav = cv2.inRange(f, (140, 55, 145), (150, 102, 200)) & 1
    white = cv2.inRange(f, (0, 0, 201), (255, 44, 255)) & 1
    m = cv2.dilate(lav, np.ones((5, 5), np.uint8))
    s2 = L.s * L.s / (1.4698 ** 2)       # pixel counts below were measured at L.s = 1.47
    n, lab, st, cen = cv2.connectedComponentsWithStats(m, 8)
    out = []
    for i in range(1, n):
        bx, by, bw, bh, a = st[i]
        if not (25 * L.s <= bw <= 60 * L.s and 25 * L.s <= bh <= 60 * L.s):
            continue
        reg = lab[by:by + bh, bx:bx + bw] == i
        if lav[by:by + bh, bx:bx + bw][reg].sum() < 250 * s2 or white[by:by + bh, bx:bx + bw][reg].sum() < 40 * s2:
            continue
        X, Y = int(cen[i][0]) + x0, int(cen[i][1]) + y0
        if any(a0 <= X <= a1 and b0 <= Y <= b1 for a0, b0, a1, b1 in (L.box(b) for b in NO_CLICK)):
            continue
        out.append((X, Y))
    return out


def find_flakes(hsv, L, corrupt=False):
    if corrupt:            # purple flakes first, then any of the usual kinds (rainbow, gold) too
        purple = find_purple_flakes(hsv, L)
        return purple + [f for f in find_flakes(hsv, L) if not any(near(f, p, 30 * L.s) for p in purple)]
    x0, y0, x1, y1 = L.box(FLAKE_REGION)
    f = hsv[y0:y1, x0:x1]
    h, s, v = f[..., 0], f[..., 1], f[..., 2]
    cyan = cv2.inRange(f, (88, 111, 151), (104, 255, 255))          # h 88-104, s > 110, v > 150
    gold = cv2.inRange(f, (5, 141, 171), (32, 255, 255))            # h 5-32, s > 140, v > 170
    m = cv2.dilate(cv2.bitwise_or(cyan, gold) & 1, np.ones((5, 5), np.uint8))
    s2 = L.s * L.s
    out = []
    for cx, cy, a, (bx, by, bw, bh) in blobs(m, int(750 * s2), int(4000 * s2)):
        if not (22 * L.s <= bw <= 75 * L.s and 22 * L.s <= bh <= 75 * L.s):
            continue
        if max(bw, bh) / min(bw, bh) >= 1.6:       # text labels are long and thin
            continue
        X, Y = cx + x0, cy + y0
        if any(a0 <= X <= a1 and b0 <= Y <= b1 for a0, b0, a1, b1 in (L.box(b) for b in NO_CLICK)):
            continue
        out.append((X, Y))
    # Rainbow snowflakes are every colour at once, so the cyan/gold masks above only catch the
    # flake on frames where its orange side happens to form a big enough blob. Look for vivid
    # blobs that contain red, orange/yellow, green *and* blue together (nothing else on the
    # playfield does: baubles are blue, gingerbread orange, the player green + purple).
    viv = cv2.inRange(f, (0, 141, 171), (255, 255, 255)) & 1        # s > 140, v > 170
    m = cv2.dilate(viv, np.ones((5, 5), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(m, 8)
    for i in range(1, n):
        bx, by, bw, bh, a = st[i]
        if not (22 * L.s <= bw <= 90 * L.s and 22 * L.s <= bh <= 90 * L.s):
            continue
        # (only inside the blob's box: masking the whole region for every blob was ~90% of
        # find_flakes' time, which ran twice a tick while collecting)
        hv = h[by:by + bh, bx:bx + bw][(lab[by:by + bh, bx:bx + bw] == i) & (viv[by:by + bh, bx:bx + bw] > 0)]
        if hv.size < 150 * s2:
            continue
        red = ((hv < 9) | (hv >= 170)).mean()
        yel = ((hv >= 9) & (hv < 35)).mean()
        grn = ((hv >= 35) & (hv < 86)).mean()
        blu = ((hv >= 86) & (hv < 126)).mean()
        if min(red, yel, grn, blu) < 0.08:      # a real rainbow flake measured >= 0.15 each
            continue
        X, Y = int(cen[i][0]) + x0, int(cen[i][1]) + y0
        if any(a0 <= X <= a1 and b0 <= Y <= b1 for a0, b0, a1, b1 in (L.box(b) for b in NO_CLICK)):
            continue
        if not any(near((X, Y), p, 30 * L.s) for p in out):
            out.insert(0, (X, Y))                  # rainbow first: worth the most
    return out


def find_ores(hsv, L, corrupt=False):
    ya, yb = L.pt(0, ORE_Y[0])[1], L.pt(0, ORE_Y[1])[1]
    out = []
    for c0, c1 in ORE_COLS:
        xa, xb = L.pt(c0, 0)[0], L.pt(c1, 0)[0]
        f = hsv[ya:yb, xa:xb]
        if corrupt:
            # corruption's pink field has dark grass tufts that "anything dark" would mistake for
            # nodes: there, a node is vivid colour that isn't the field's own pink/purple (baubles),
            # or pale blue (the milk-and-cookies glass - the drifting clouds are pale *pink*)
            h, sat, v = f[..., 0], f[..., 1], f[..., 2]
            vivid = (sat > 120) & (v > 80) & ~((h >= 125) & (h <= 165))
            pale_blue = (h >= 85) & (h <= 128) & (sat >= 15) & (sat <= 120) & (v > 150)
            # brown/tan: the broom node (grey-brown sticks, tan bristles) - too dull for "vivid"
            brown = (h >= 5) & (h <= 28) & (sat >= 25) & (v >= 50)
            m = (vivid | pale_blue | brown).astype(np.uint8)
        else:
            m = ((f[..., 2] < 120) | (f[..., 1] > 120)).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        for cx, cy, a, (bx, by, bw, bh) in blobs(m, int(120 * L.s ** 2), int(3000 * L.s ** 2)):
            if bw >= 18 * L.s and bh >= 18 * L.s:  # skip "+1 Bauble" style text
                out.append((cx + xa, cy + ya))
    out.sort(key=lambda p: (p[0] > L.pt(1270, 0)[0], p[1]))   # left column top->bottom, then right
    return out


# ---------------------------------------------------------------- input
class Pointer:
    """Sends touch-like mouse messages straight to the game's CROSVM window."""

    def __init__(self):
        self.down_at = None
        self.top = self.child = None
        self.last_move = 0.0

    def _lp(self, x, y):
        r = wt.RECT()
        u.GetWindowRect(self.top, ctypes.byref(r))
        p = wt.POINT(r.left + x, r.top + y)
        u.ScreenToClient(self.child, ctypes.byref(p))
        return (p.y << 16) | (p.x & 0xFFFF)

    def press(self, x, y):
        self.release()
        if DRY:
            self.down_at = (x, y); return
        lp = self._lp(x, y)
        u.PostMessageW(self.child, WM_MOUSEMOVE, 0, lp)
        u.PostMessageW(self.child, WM_LBUTTONDOWN, MK_LBUTTON, lp)
        self.down_at, self.last_move = (x, y), time.time()

    def keepalive(self):
        if self.down_at and not DRY and time.time() - self.last_move > 0.4:
            u.PostMessageW(self.child, WM_MOUSEMOVE, MK_LBUTTON, self._lp(*self.down_at))
            self.last_move = time.time()

    def release(self):
        if self.down_at and not DRY:
            u.PostMessageW(self.child, WM_LBUTTONUP, 0, self._lp(*self.down_at))
        self.down_at = None

    def tap(self, x, y, hold=0.05):
        self.press(x, y)
        time.sleep(hold)
        self.release()


def user_touching(top, state):
    """True if the real mouse moved over the visible game window recently.
    Uses the window actually under the cursor, so other windows (or the taskbar)
    covering the game don't count as 'using the game'."""
    p = wt.POINT(); u.GetCursorPos(ctypes.byref(p))
    u.WindowFromPoint.restype = wt.HWND
    u.WindowFromPoint.argtypes = [wt.POINT]
    u.GetAncestor.restype = wt.HWND
    under = u.WindowFromPoint(p)
    inside = bool(under) and u.GetAncestor(under, 2) == top      # GA_ROOT
    now = time.time()
    if inside and state.get("pos") != (p.x, p.y):
        state["last"] = now
    state["pos"] = (p.x, p.y)
    return now - state.get("last", 0) < USER_PAUSE


CLICK_PAUSE = 5.0         # seconds to back off after you click (or hold a button) on the game


class ClickWatch(threading.Thread):
    """Watches the real mouse buttons ~60x/s. A press counts as 'using the game' when the
    window under the cursor belongs to the game. Merely moving over the game doesn't count.
    (The helper's own clicks are posted messages, so they never show up here.)
    The back-off ends at once when you click anywhere outside the game (the helper, the taskbar,
    another window) or another window comes to the front (Alt+Tab) - you've left the game.

    For the idle waits ("you haven't used the game for N s", idle_s()) any real input counts, not
    just clicks: the mouse moving or the wheel turning over the game, or a key pressed while the game
    is the window in front (that's how Parsec / remote input arrives too). Windows' own "last input"
    clock (GetLastInputInfo) says when there was input; the helper's own clicks are posted messages,
    which never move it. The clock starts when the helper starts, so it never thinks you've been away
    for years (Dec 21: "You hadn't clicked the game for 1797897401 s" just after starting)."""

    def __init__(self):
        super().__init__(daemon=True)
        self.top = None
        self.last = 0.0              # back-off clock (ended early when you leave the game)
        self.last_click = 0.0        # when you really last clicked the game (for the idle waits)
        self.last_used = time.time() # when you last used the game in any way (starts at helper start)
        self._input_tick = None
        self.fg_at_click = None
        self.left_at = 0.0           # when the back-off was last ended early (for the log)

    def run(self):
        u.WindowFromPoint.restype = wt.HWND
        u.WindowFromPoint.argtypes = [wt.POINT]
        u.GetAncestor.restype = wt.HWND
        u.GetForegroundWindow.restype = wt.HWND
        for vk in (0x01, 0x02, 0x04):
            u.GetAsyncKeyState(vk)       # clear any stale "pressed since last check" from before we started
        li = _LastInput(ctypes.sizeof(_LastInput), 0)
        while True:
            time.sleep(0.016)
            top = self.top
            if not top:
                continue
            # any real input since the last look, while you're on the game -> you're using it
            if u.GetLastInputInfo(ctypes.byref(li)):
                if self._input_tick is not None and li.dwTime != self._input_tick and self._on_game(top):
                    self.last_used = time.time()
                self._input_tick = li.dwTime
            backing_off = self.touching()
            # high bit = held now, low bit = pressed since the last check (catches quick taps)
            down = any(u.GetAsyncKeyState(vk) & 0x8001 for vk in (0x01, 0x02, 0x04))
            if down:
                p = wt.POINT(); u.GetCursorPos(ctypes.byref(p))
                under = u.WindowFromPoint(p)
                if under and u.GetAncestor(under, 2) == top:      # GA_ROOT
                    self.last = self.last_click = time.time()
                    self.fg_at_click = None
                    continue
                if backing_off:                                    # clicked somewhere else: you've left
                    self.last, self.left_at = 0.0, time.time()
                continue
            # another window came to the front since your click on the game (Alt+Tab...). The window
            # in front is noted 0.5 s after the click (the game may get focus a moment after the press)
            if backing_off:
                fg = u.GetForegroundWindow()
                if time.time() - self.last < 0.5:
                    self.fg_at_click = fg
                elif self.fg_at_click and fg and fg != self.fg_at_click:
                    self.last, self.left_at = 0.0, time.time()

    def touching(self):
        return time.time() - self.last < CLICK_PAUSE

    @staticmethod
    def _on_game(top):
        """The game is the window in front, or the mouse is over the game."""
        if u.GetForegroundWindow() == top:
            return True
        p = wt.POINT(); u.GetCursorPos(ctypes.byref(p))
        under = u.WindowFromPoint(p)
        return bool(under) and u.GetAncestor(under, 2) == top      # GA_ROOT

    def idle_s(self, now=None):
        """Seconds since you last used the game (clicked it, moved the mouse over it, typed into it),
        counted from when the helper started at most."""
        now = time.time() if now is None else now
        return max(0.0, now - max(self.last_click, self.last_used))


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


def near(a, b, d):
    return abs(a[0] - b[0]) <= d and abs(a[1] - b[1]) <= d


# ---------------------------------------------------------------- main loop
def main():
    k.CreateMutexW.restype = wt.HANDLE
    global _mutex
    _mutex = k.CreateMutexW(None, False, "Local\\IdleObeliskEventCollector")
    if k.GetLastError() == 183:
        print("Event Collector is already running in another window - closing this one.")
        time.sleep(4); return

    ptr = Pointer()
    target = None            # ore we're working on (window coords)
    target_since = 0.0
    missing = 0              # consecutive frames the target has been undetected
    hidden_since = None      # when the event playfield stopped being visible
    skip = []                # [(pos, until)] ores we gave up on
    flake_hist = []          # [(pos, time)] recent flake clicks
    flake_ignore = []        # [(pos, until)] spots that keep "looking like" a flake (player effects)
    stats = {"flakes": 0, "ores": 0}
    last_status, mouse_state, paused, key_was = time.time(), {}, False, False
    why_idle = None

    def idle(reason):
        nonlocal why_idle, target
        ptr.release()
        if reason != why_idle:
            log(reason)
            why_idle = reason

    log("Event Collector running" + (" (DRY RUN - no clicks)" if DRY else "") +
        ". F8 = pause/resume, Ctrl+C = stop.")
    while True:
        time.sleep(LOOP_DELAY)
        now = time.time()

        key = bool(u.GetAsyncKeyState(PAUSE_KEY) & 0x8000)
        if key and not key_was:
            paused = not paused
            log("Paused (F8 to resume)." if paused else "Resumed.")
            if paused:
                ptr.release()
        key_was = key
        if paused:
            continue

        top, child = find_windows()
        if not top or not child:
            idle("Game window not found - waiting..."); time.sleep(2); continue
        ptr.top, ptr.child = top, child
        img = capture(top)
        if img is None:
            idle("Game window minimized - waiting (covered is fine, minimized is not)."); time.sleep(1); continue
        cv = find_canvas(img)
        if not cv:
            idle("Can't find the game area - waiting..."); time.sleep(1); continue
        L = Layout(cv)
        if user_touching(top, mouse_state):
            idle("You're using the game - backing off."); continue
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        if not event_visible(hsv, L):
            # Every wave change has a ~0.35 s black fade; only mention it if it lasts (tab switched)
            hidden_since = hidden_since or now
            ptr.release()
            if now - hidden_since > 2:
                idle("Event playfield not visible (another tab open?) - waiting.")
            time.sleep(0.1); continue
        hidden_since = None
        if why_idle:
            log("Collecting.")
            why_idle = None

        d = 22 * L.s
        # ---- snowflakes first
        flake_ignore = [(p, t) for p, t in flake_ignore if t > now]
        flake_hist = [(p, t) for p, t in flake_hist if now - t < 3]
        all_ores = find_ores(hsv, L)
        # A gold "flake" sitting on an ore node is a golden ore - leave it to the ore logic
        flakes = [f for f in find_flakes(hsv, L)
                  if not any(near(f, p, 2 * d) for p, _ in flake_ignore)
                  and not any(near(f, o, d) for o in all_ores)]
        if flakes:
            f = flakes[0]
            ptr.tap(*f)
            stats["flakes"] += 1
            flake_hist.append((f, now))
            log(f"Snowflake clicked at {f}", True)
            if sum(near(f, p, 2 * d) for p, _ in flake_hist) >= 4:   # not going away: not a real flake
                flake_ignore.append((f, now + 6))
                stats["flakes"] -= 4
                log(f"Ignoring a flake-like spot at {f} for a few seconds", True)
            continue   # re-press the ore on the next loop

        # ---- ores
        skip = [(p, t) for p, t in skip if t > now]
        ores = [o for o in all_ores if not any(near(o, p, d) for p, _ in skip)]
        if target:
            # While held, the node's yellow health bar merges with it and pulls its centre
            # upward by ~25 px, so allow that drift (but not as far as the next slot, ~51 px).
            match = next((o for o in ores if abs(o[0] - target[0]) <= d
                          and abs(o[1] - target[1]) <= 42 * L.s), None)
            missing = 0 if match else missing + 1
            if match is None and missing < 4:   # brief dropouts (e.g. a snowflake drifting over it)
                pass
            elif match is None:
                stats["ores"] += 1
                log(f"Ore mined at {target}", True)
                target = None
                ptr.release()
            elif now - target_since > ORE_TIMEOUT:
                log(f"Ore at {target} didn't finish in {ORE_TIMEOUT}s - skipping it for {ORE_SKIP}s.")
                skip.append((target, now + ORE_SKIP))
                target = None
                ptr.release()
        if not target and ores:
            target, target_since = ores[0], now
        if target:
            if ptr.down_at != target:
                ptr.press(*target)
            else:
                ptr.keepalive()

        if now - last_status > 120:
            last_status = now
            log(f"Totals: {stats['flakes']} snowflake clicks, {stats['ores']} ores mined.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass


# ---------------------------------------------------------------- the "Seasonal (Christmas)" menu
# Its dropdown button (right end of the Seasonal bar) opens a dark info panel (snowfall, flake chances,
# multipliers, totals) over most of the playfield. While it's open nothing can be collected and the
# Fight view doesn't look like the Fight view. It's recognised by that dark panel together with the
# button's arrow pointing up (templates/seasonal_up.png vs seasonal_down.png, captured Dec 9).
SEASONAL_BTN = (1454, 282)
_SEASONAL_T = {}


def seasonal_menu_open(img, L):
    x0, y0, x1, y1 = L.box((1075, 330, 1465, 690))
    v = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)[..., 2]
    if (v < 60).mean() < 0.7:
        return False
    if not _SEASONAL_T:
        for k in ("up", "down"):
            _SEASONAL_T[k] = cv2.imread(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                     "templates", f"seasonal_{k}.png"), cv2.IMREAD_GRAYSCALE)
    x0, y0, x1, y1 = L.box((1434, 262, 1474, 302))           # a little room around the button
    g = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    sc = {}
    for k, t in _SEASONAL_T.items():
        if t is None:
            return False
        tt = cv2.resize(t, None, fx=L.s / 1.4698, fy=L.s / 1.4698) if abs(L.s - 1.4698) > 0.02 else t
        if tt.shape[0] > g.shape[0] or tt.shape[1] > g.shape[1]:
            return False
        sc[k] = cv2.matchTemplate(g, tt, cv2.TM_CCOEFF_NORMED).max()
    return sc["up"] > 0.8 and sc["up"] > sc["down"] + 0.1
