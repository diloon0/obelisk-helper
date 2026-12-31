"""The game window: finding it, taking pictures of it, the layout of the game inside it, sending
taps to it, and noticing when you're using it. Every other part of the helper builds on this.

(The name is from the Christmas 2026 event, when this file also collected snowflakes and ore. That
code is kept under the git tag christmas-event-2026.)

- Pictures work while the game is covered by other windows, but not while it's minimised.
- Taps are sent straight to the game window, so your real mouse is never moved.
- ClickWatch notices your own clicks on the game, so the helper backs off while you play.
"""
import ctypes, ctypes.wintypes as wt, sys, time, os, threading
import numpy as np
import cv2
import front
import wgc
# OpenCV splits each image operation over every CPU thread (32 here). On a frame this size that
# cost ~78 ms of CPU for a 5 ms job, several times a second; 1 thread: ~14 ms of CPU, 15 ms wall
# (2 threads saved a few ms of wall time but cost more CPU overall).
cv2.setNumThreads(1)

# ---- layout, measured on a 1740x1080 window whose game canvas starts at (164, 63), 1524 px wide.
# Everything is scaled from the canvas, which the game anchors at its top-left.
REF_CX, REF_CY, REF_CW = 164, 63, 1524
WINDOW_TITLE = "Idle Obelisk Miner"
HERE = os.path.dirname(os.path.abspath(__file__))
u, g = ctypes.windll.user32, ctypes.windll.gdi32
u.SetProcessDPIAware()
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON = 0x200, 0x201, 0x202, 1
DRY = "--dry-run" in sys.argv


# ---------------------------------------------------------------- window / capture
def real_pixels():
    """From now on this thread sees windows, pictures and taps in the screen's real pixels, whatever its scale.
    Without it Windows keeps using the scale from when the program started: after Parsec changed 125 % to 100 %
    (Dec 23), every picture was a stretched copy, and Contracts' progress line couldn't be read."""
    try:
        f = u.SetThreadDpiAwarenessContext
        f.restype, f.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
        return bool(f(ctypes.c_void_p(-4)))                 # per-monitor aware v2
    except AttributeError:                                  # older Windows
        return False


def _my_dpi(h):
    """The scale this thread measures window h in."""
    try:
        u.GetThreadDpiAwarenessContext.restype = u.MonitorFromWindow.restype = ctypes.c_void_p
        if u.GetAwarenessFromDpiAwarenessContext(ctypes.c_void_p(u.GetThreadDpiAwarenessContext())) == 2:
            x, y = ctypes.c_uint(), ctypes.c_uint()
            m = ctypes.c_void_p(u.MonitorFromWindow(wt.HWND(h), 2))
            if ctypes.windll.shcore.GetDpiForMonitor(m, 0, ctypes.byref(x), ctypes.byref(y)) == 0:
                return x.value
    except (AttributeError, OSError):
        pass
    return u.GetDpiForSystem()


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
        kz = u.GetDpiForWindow(h) / max(1, _my_dpi(h))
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


def look(h, read, boxes=None):
    """read(img) on the game as it is now, copying only the pixels `read` asks for; the same answer as
    read(capture(h)), several times faster - more so with `boxes`, the areas (x0, y0, x1, y1) `read` stays
    inside (anything outside them is garbage). None if the game can't be seen."""
    if not u.IsIconic(h):
        got = wgc.look(h, read, boxes)
        if got is not None:
            return got[0]
    img = capture(h)
    return None if img is None else read(img)


_canvas_y = [0]                 # row the top bar was on last time: checked first (it rarely moves)


_last_canvas = [None]          # (result, capture shape, when) of the last time the mauve bar was found
CANVAS_HOLD = 5.0              # s a different place, or none, must last in an unchanged window before it's believed


def find_canvas(bgr):
    """Game canvas by its mauve top bar -> (x0, y0, scale vs reference) or None.
    Some menus recolour that bar (the Stargazing menu turns it navy): then the last position is
    kept, as long as the capture is the same size and that row is still one solid bar.
    The game's "Free bomb" line drifts up across the bar and dims part of it: the game then seems smaller, or a bit
    lower, for a second or two (Dec 24: no button was where it should be, for up to 9 s). Hence CANVAS_HOLD."""
    cv, last, now = _find_mauve(bgr), _last_canvas[0], time.time()
    same = last and last[1] == bgr.shape
    if cv and (not same or cv == last[0] or not 0 <= now - last[2] < CANVAS_HOLD):
        _last_canvas[0] = (cv, bgr.shape, now)
        return cv
    if same and (cv or now - last[2] < CANVAS_HOLD or _solid_bar(bgr, last[0])):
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


# ---------------------------------------------------------------- input
class Pointer:
    """Sends touch-like mouse messages straight to the game's CROSVM window."""

    def __init__(self):
        self.down_at = self.last = None                  # last: where the last tap was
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
        self.last = (x, y)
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

    def wheel(self, x, y, notches):
        """Mouse wheel over a point (positive = up). Unlike a drag it can't press a button."""
        if DRY:
            return
        r = wt.RECT()
        u.GetWindowRect(self.top, ctypes.byref(r))
        lp = (((r.top + y) & 0xFFFF) << 16) | ((r.left + x) & 0xFFFF)
        for _ in range(abs(notches)):
            u.PostMessageW(self.child, 0x020A, ((120 if notches > 0 else -120) & 0xFFFF) << 16, lp)
            time.sleep(0.05)


LEFT_ALONE = 300.0       # s without any mouse or keyboard input after which a game left in front is no longer "in use"


class ClickWatch(threading.Thread):
    """Are you using the game? (Dylan's rule, Dec 23) Yes while its window is the one in front, however it got
    there (a click on it, the taskbar, Alt+Tab). No from the moment anything else is: the taskbar, the helper,
    another app. Where the mouse is or moves doesn't matter. The helper's own taps are posted messages, which
    never bring the game to the front.

    One exception, for a computer left running on its own: a game that was left in front while nobody has
    touched the mouse or keyboard for LEFT_ALONE s (Parsec closed, say) isn't in use either.

    touching() looks at that very moment. The thread only notes when the game was last in use (last_used)."""

    def __init__(self):
        super().__init__(daemon=True)
        self.top = None
        self.last_used = 0.0

    def run(self):
        while True:
            time.sleep(0.016)
            if self.touching():
                self.last_used = time.time()

    def touching(self):
        return bool(self.top) and self._front() == self.top and self._input_age() < LEFT_ALONE and front.last_input() != front.own

    def left_in_front(self):
        """The game is in front, but nobody has been at the computer for a while."""
        return bool(self.top) and self._front() == self.top and self._input_age() >= LEFT_ALONE

    @staticmethod
    def button_down():
        """You're holding a mouse button right now."""
        return any(u.GetAsyncKeyState(vk) & 0x8000 for vk in (0x01, 0x02, 0x04))

    @staticmethod
    def _front():
        u.GetForegroundWindow.restype = wt.HWND
        u.GetAncestor.restype = wt.HWND
        h = u.GetForegroundWindow()
        return u.GetAncestor(h, 2) if h else None                 # GA_ROOT

    @staticmethod
    def _input_age():
        """Seconds since the last mouse or keyboard input anywhere on this computer."""
        li = _LastInput(ctypes.sizeof(_LastInput), 0)
        if not u.GetLastInputInfo(ctypes.byref(li)):
            return 0.0
        return ((ctypes.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]
