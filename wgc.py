"""Window pictures through Windows Graphics Capture (the way OBS captures a window).

PrintWindow makes Windows redraw the whole window for every picture: ~46 ms each, about six a second,
during which the screen (and the mouse) can't update - measured Dec 18: 15-22 % of screen frames came
late with the helper running, 0.1 % without it. Graphics Capture hands over the frame Windows has
already drawn.

grab(hwnd) -> BGR numpy image the size of the window's GetWindowRect (what event_collector.capture
always returned), or None when no fresh picture can be had this way (the caller then uses PrintWindow).
A picture is never older than FRESH s at the moment of the call.

Plain ctypes: no packages needed. Only reads the screen; it never touches the game.
"""
import ctypes, threading, time, uuid
from ctypes import wintypes as wt
import cv2
import numpy as np

FRESH = 0.030        # s: a frame at most this old counts as "now"
WAIT = 0.120         # s to wait for a newer one (the game redraws ~60 times a second)
RETRY = 10.0         # s before trying again after it couldn't be set up
CHANGED = 1.0        # s without a picture, soon after the window's scale/size changed, before it's set up again
CHANGED_WATCH = 15.0 # s after such a change that the 1 s rule applies
STALE = 6.0          # s of no pictures from a running capture before it's thrown away and set up again
SHORT_WAIT = 0.035   # s to wait instead of WAIT once several grabs in a row gave nothing
BUFFERS = 2          # while these are full Windows stops copying frames, so it costs nothing between grabs

HR = ctypes.c_long
VP = ctypes.c_void_p


class SIZE(ctypes.Structure):
    _fields_ = [("w", ctypes.c_int32), ("h", ctypes.c_int32)]


class MAPPED(ctypes.Structure):
    _fields_ = [("data", VP), ("row", ctypes.c_uint), ("depth", ctypes.c_uint)]


class TEXDESC(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint) for n in ("w", "h", "mips", "array", "format", "samples", "quality",
                                             "usage", "bind", "cpu", "misc")]


def _iid(s):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(s).bytes_le)


IID_ITEM_INTEROP = _iid("3628E81B-3CAC-4C60-B7F4-23CE0E0C3356")
IID_ITEM = _iid("79C3F95B-31F7-4EC2-A464-632EF5D30760")
IID_POOL_STATICS2 = _iid("589B103F-6BBC-5DF5-A991-02E28B3B66D5")
IID_SESSION2 = _iid("2C39AE40-7D2E-5044-804E-8B6799D4CF9E")        # cursor on/off
IID_SESSION3 = _iid("F2CDD966-22AE-5EA1-9596-3A289344C3BE")        # border on/off
IID_CLOSABLE = _iid("30D5A829-7FA4-4026-83BB-D75BAE4EA99E")
IID_DXGI_ACCESS = _iid("A9B3D012-3DF2-4EE3-B8D1-8695F457D3C1")
IID_TEXTURE2D = _iid("6F15AAF2-D208-4E89-9AB4-489535D34F9C")
IID_DXGI_DEVICE = _iid("54EC77FA-1377-44E6-8C32-88FD5F44C84C")
IID_D3D_DEVICE = _iid("A37624AB-8D5F-4650-9D3E-9EAE3D9BC670")
BGRA8 = 87


class Error(Exception):
    pass


def _call(obj, index, types, *args):
    """Call method number `index` of a COM object."""
    vt = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(VP)))[0]
    return ctypes.WINFUNCTYPE(HR, VP, *types)(vt[index])(obj, *args)


def _ok(hr, what):
    if hr < 0:
        raise Error(f"{what}: 0x{hr & 0xFFFFFFFF:08X}")


def _release(obj):
    if obj:
        vt = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(VP)))[0]
        ctypes.WINFUNCTYPE(ctypes.c_ulong, VP)(vt[2])(obj)


def _query(obj, iid):
    out = VP()
    _ok(_call(obj, 0, (VP, VP), iid, ctypes.byref(out)), "QueryInterface")
    return out


def _close(obj):
    """Close a WinRT object and let go of it."""
    if obj:
        try:
            c = _query(obj, IID_CLOSABLE)
            _call(c, 6, ())
            _release(c)
        except Error:
            pass
        _release(obj)


_k32 = ctypes.WinDLL("kernel32")
_u32 = ctypes.WinDLL("user32")
_dwm = ctypes.WinDLL("dwmapi")
_dwm.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, VP, wt.DWORD]
try:
    _u32.SetThreadDpiAwarenessContext.restype = VP
    _u32.SetThreadDpiAwarenessContext.argtypes = [VP]
except AttributeError:                          # older Windows: no per-thread DPI awareness
    pass
_qpf = ctypes.c_int64()


def _real_box(hwnd):
    """(window rect, visible frame, dpi) in real screen pixels, or None.
    Dec 22 (desktop): the helper is 'system DPI aware', and the system DPI is fixed when it starts.
    When Parsec connects or disconnects the screen changes (2560x1600 <-> the 4K monitor, 125 % <-> 100 %),
    and from then on Windows reports the window in scaled coordinates while the captured frames stay in
    real pixels - the sizes never matched again, so the smooth way was never used. Measuring in real
    pixels (this thread only, for this call) keeps the two in step whatever the screen does."""
    old = None
    try:
        old = _u32.SetThreadDpiAwarenessContext(VP(-4))      # per-monitor aware v2
    except AttributeError:
        pass
    try:
        r, e = wt.RECT(), wt.RECT()
        _u32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
        if _dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(e), ctypes.sizeof(e)) < 0:
            return None
        try:
            dpi = _u32.GetDpiForWindow(wt.HWND(hwnd))
        except AttributeError:
            dpi = 0
        return r, e, dpi
    finally:
        if old:
            _u32.SetThreadDpiAwarenessContext(VP(old))
_k32.QueryPerformanceFrequency(ctypes.byref(_qpf))


def _now():
    """The clock frames are stamped with, in s."""
    q = ctypes.c_int64()
    _k32.QueryPerformanceCounter(ctypes.byref(q))
    return q.value / _qpf.value


def _factory(name, iid):
    cb = ctypes.WinDLL("combase")
    s, out = VP(), VP()
    _ok(cb.WindowsCreateString(ctypes.c_wchar_p(name), len(name), ctypes.byref(s)), "WindowsCreateString")
    try:
        _ok(ctypes.c_long(cb.RoGetActivationFactory(s, iid, ctypes.byref(out))).value, name)
    finally:
        cb.WindowsDeleteString(s)
    return out


def _keep_mta():
    """One parked thread keeps the multithreaded apartment alive for every thread that grabs."""
    ready = threading.Event()

    def park():
        ctypes.WinDLL("combase").RoInitialize(1)
        ready.set()
        threading.Event().wait()
    threading.Thread(target=park, name="wgc-apartment", daemon=True).start()
    ready.wait(5)


class View:
    """A frame still in the graphics card's hands, indexed like a capture (img[ys, xs] or
    img[y0:y1, x0:x1]) but copying only the pixels asked for. Only valid inside `read`."""

    def __init__(self, src, ox, oy, shape):
        self.src, self.ox, self.oy, self.shape = src, ox, oy, shape

    def __getitem__(self, k):
        y, x = k
        if isinstance(y, slice):
            cut = lambda s, o, n: slice(max(0, (s.start or 0) - o), max(0, (n if s.stop is None else s.stop) - o))
            return self.src[cut(y, self.oy, self.shape[0]), cut(x, self.ox, self.shape[1]), :3].copy()
        y = np.clip(np.asarray(y) - self.oy, 0, self.src.shape[0] - 1)
        x = np.clip(np.asarray(x) - self.ox, 0, self.src.shape[1] - 1)
        return self.src[y, x, :3]


class Grabber:
    """One window's capture session."""

    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.dev = self.ctx = self.rtdev = self.item = self.pool = self.session = self.staging = None
        self.stage_size = None
        self.last = None                     # (time stamp, picture) of the newest frame
        self.why = ""                        # why the last grab gave no picture
        try:
            self._open()
        except Exception:
            self.close()
            raise

    def _open(self):
        self.dev, self.ctx = VP(), VP()
        _ok(ctypes.c_long(ctypes.WinDLL("d3d11").D3D11CreateDevice(
            None, 1, None, 0x20, None, 0, 7, ctypes.byref(self.dev), None, ctypes.byref(self.ctx))).value,
            "D3D11CreateDevice")
        dxgi, insp = _query(self.dev, IID_DXGI_DEVICE), VP()
        _ok(ctypes.c_long(ctypes.WinDLL("d3d11").CreateDirect3D11DeviceFromDXGIDevice(
            dxgi, ctypes.byref(insp))).value, "CreateDirect3D11DeviceFromDXGIDevice")
        _release(dxgi)
        self.rtdev = _query(insp, IID_D3D_DEVICE)
        _release(insp)
        interop = _factory("Windows.Graphics.Capture.GraphicsCaptureItem", IID_ITEM_INTEROP)
        self.item = VP()
        hr = _call(interop, 3, (wt.HWND, VP, VP), self.hwnd, IID_ITEM, ctypes.byref(self.item))
        _release(interop)
        _ok(hr, "CreateForWindow")
        self.size = SIZE()
        _ok(_call(self.item, 7, (VP,), ctypes.byref(self.size)), "item size")
        st = _factory("Windows.Graphics.Capture.Direct3D11CaptureFramePool", IID_POOL_STATICS2)
        self.pool = VP()
        hr = _call(st, 6, (VP, ctypes.c_int, ctypes.c_int, SIZE, VP),
                   self.rtdev, BGRA8, BUFFERS, self.size, ctypes.byref(self.pool))
        _release(st)
        _ok(hr, "CreateFreeThreaded")
        self.session = VP()
        _ok(_call(self.pool, 10, (VP, VP), self.item, ctypes.byref(self.session)), "CreateCaptureSession")
        for iid, what in ((IID_SESSION2, "cursor"), (IID_SESSION3, "border")):   # neither in the picture /
            try:                                                                 # around the window
                s = _query(self.session, iid)
                _call(s, 7, (ctypes.c_ubyte,), 0)
                _release(s)
            except Error:
                pass
        _ok(_call(self.session, 6, ()), "StartCapture")

    def close(self):
        for n in ("session", "pool"):
            _close(getattr(self, n))
            setattr(self, n, None)
        for n in ("staging", "item", "rtdev", "ctx", "dev"):
            _release(getattr(self, n))
            setattr(self, n, None)

    def _next(self):
        """The next waiting frame as (object, time stamp, size), or None."""
        f = VP()
        _ok(_call(self.pool, 7, (VP,), ctypes.byref(f)), "TryGetNextFrame")
        if not f:
            return None
        t, sz = ctypes.c_int64(), SIZE()
        _call(f, 7, (VP,), ctypes.byref(t))
        _call(f, 8, (VP,), ctypes.byref(sz))
        return f, t.value / 1e7, sz

    def _pixels(self, frame, out, ox, oy, read=None, boxes=None):
        """Copy a frame into `out` (BGR) with its corner at (ox, oy). With `read`, nothing is copied:
        read(View) picks out the few pixels it needs instead (copying all 8 million at 4K takes ~29 ms).
        `boxes` [(x0, y0, x1, y1), ...] in capture px: the graphics card only hands over those areas."""
        surf, acc, tex = VP(), None, VP()
        _ok(_call(frame, 6, (VP,), ctypes.byref(surf)), "Surface")
        try:
            acc = _query(surf, IID_DXGI_ACCESS)
            _ok(_call(acc, 3, (VP, VP), IID_TEXTURE2D, ctypes.byref(tex)), "GetInterface")
            d = TEXDESC()
            vt = ctypes.cast(tex, ctypes.POINTER(ctypes.POINTER(VP)))[0]
            ctypes.WINFUNCTYPE(None, VP, VP)(vt[10])(tex, ctypes.byref(d))
            if self.stage_size != (d.w, d.h):
                _release(self.staging)
                self.staging = VP()
                sd = TEXDESC(d.w, d.h, 1, 1, d.format, 1, 0, 3, 0, 0x20000, 0)
                _ok(_call(self.dev, 5, (VP, VP, VP), ctypes.byref(sd), None, ctypes.byref(self.staging)),
                    "CreateTexture2D")
                self.stage_size = (d.w, d.h)
            vt = ctypes.cast(self.ctx, ctypes.POINTER(ctypes.POINTER(VP)))[0]
            if boxes:
                part = ctypes.WINFUNCTYPE(None, VP, VP, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint,
                                          VP, ctypes.c_uint, VP)(vt[46])          # CopySubresourceRegion
                for x0, y0, x1, y1 in boxes:
                    x0, y0 = max(0, int(x0) - ox), max(0, int(y0) - oy)
                    x1, y1 = min(d.w, int(x1) - ox), min(d.h, int(y1) - oy)
                    if x1 > x0 and y1 > y0:
                        b = (ctypes.c_uint * 6)(x0, y0, 0, x1, y1, 1)
                        part(self.ctx, self.staging, 0, x0, y0, 0, tex, 0, ctypes.byref(b))
            else:
                ctypes.WINFUNCTYPE(None, VP, VP, VP)(vt[47])(self.ctx, self.staging, tex)
            m = MAPPED()
            _ok(_call(self.ctx, 14, (VP, ctypes.c_uint, ctypes.c_int, ctypes.c_uint, VP),
                      self.staging, 0, 1, 0, ctypes.byref(m)), "Map")
            try:
                buf = (ctypes.c_ubyte * (m.row * d.h)).from_address(m.data)
                src = np.frombuffer(buf, np.uint8).reshape(d.h, m.row // 4, 4)
                if read is not None:
                    return read(View(src[:d.h, :d.w], ox, oy, out))
                w = min(d.w, out.shape[1] - ox)
                h = min(d.h, out.shape[0] - oy)
                out[oy:oy + h, ox:ox + w] = cv2.cvtColor(src[:h, :w], cv2.COLOR_BGRA2BGR)
            finally:
                ctypes.WINFUNCTYPE(None, VP, VP, ctypes.c_uint)(vt[15])(self.ctx, self.staging, 0)
        finally:
            for o in (tex, acc, surf):
                _release(o)

    def grab(self, wait=WAIT, read=None, boxes=None):
        """A picture no older than FRESH s, or None if none came within `wait` s (self.why says why)."""
        cr = wt.RECT()                                   # the window as the caller sees it
        _u32.GetWindowRect(wt.HWND(self.hwnd), ctypes.byref(cr))
        box = _real_box(self.hwnd)                       # and in real pixels, like the frames
        if box is None:
            self.why = "no window frame"
            return None
        r, e, _ = box
        t0 = _now()
        best = None
        try:
            while True:
                f = self._next()
                if f is None:
                    if best and best[1] >= t0 - FRESH:
                        break
                    if _now() - t0 > wait:
                        self.why = "only old frames" if best else "no new frames"
                        return None
                    time.sleep(0.002)
                    continue
                if best:
                    _close(best[0])
                best = f
                if (f[2].w, f[2].h) != (self.size.w, self.size.h):        # the window was resized
                    self.size = f[2]
                    _close(best[0])
                    best = None
                    _ok(_call(self.pool, 6, (VP, ctypes.c_int, ctypes.c_int, SIZE),
                              self.rtdev, BGRA8, BUFFERS, self.size), "Recreate")
            # the frame must be the window as it stands now (not caught in the middle of a resize)
            if (self.size.w, self.size.h) != (e.right - e.left, e.bottom - e.top):
                self.why = (f"frame {self.size.w}x{self.size.h} vs window "
                            f"{e.right - e.left}x{e.bottom - e.top}")
                return None
            ox, oy = e.left - r.left, e.top - r.top
            W, H = r.right - r.left, r.bottom - r.top
            if ox < 0 or oy < 0 or ox >= W or oy >= H:
                self.why = f"window frame {e.left},{e.top} outside its rect {r.left},{r.top} {W}x{H}"
                return None
            cw, ch = cr.right - cr.left, cr.bottom - cr.top
            if read is not None:
                if (cw, ch) != (W, H):                   # scaled coordinates: only the full picture will do
                    self.why = "scaled"
                    return None
                return (self._pixels(best[0], (H, W, 3), ox, oy, read, boxes),)
            out = np.zeros((H, W, 3), np.uint8)
            self._pixels(best[0], out, ox, oy)
            if (cw, ch) != (W, H) and cw > 0 and ch > 0:
                # the caller works in scaled coordinates: hand it the picture at that size (as PrintWindow does)
                out = cv2.resize(out, (cw, ch), interpolation=cv2.INTER_AREA)
            return out
        finally:
            if best:
                _close(best[0])


_lock = threading.Lock()
_grabber = None
_bad_until = 0.0
_mta = False
last_error = ""                     # why the last attempt to set it up failed
stats = {"calls": 0, "grabs": 0}
_last_good = [0.0]                  # when the current capture last gave a picture
_fails = [0]                        # grabs in a row that gave no picture
last_reason = ""                    # why the last grab gave no picture


def _look(hwnd):
    """The window's scale and visible box: when either changes the capture is set up again."""
    box = _real_box(hwnd)
    if box is None:
        return None
    _, e, dpi = box
    return dpi, e.right - e.left, e.bottom - e.top


def grab(hwnd):
    """See the top of the file. Any thread; never raises."""
    global _grabber, _bad_until, _mta, last_error, last_reason
    with _lock:
        stats["calls"] += 1
        if time.time() < _bad_until:
            return None
        try:
            if _grabber and _grabber.hwnd != hwnd:
                _grabber.close()
                _grabber = None
            look = _look(hwnd)
            if _grabber and look != _grabber.look:
                _grabber.look, _grabber.changed = look, time.time()
            t = time.time()
            if _grabber and _grabber.changed and t - _grabber.changed > CHANGED_WATCH:
                _grabber.changed = 0.0              # long enough after the change: back to the STALE rule
            if (_grabber and _grabber.changed and t - _grabber.changed > CHANGED
                    and t - _last_good[0] > CHANGED):
                # Dec 22 (desktop): closing Parsec switches the screen's scale (125 % -> 100 % and back),
                # and the window gets redrawn at the new size. A capture made before that can hand over
                # a few more pictures, then none at all (OBS's kept going). So for a while after a change,
                # 1 s without a picture is enough to set it up again for the window as it is now.
                last_reason = f"pictures stopped after the window's scale/size changed (now {look})"
                _grabber.close()
                _grabber = None
            if _grabber is None:
                if not _mta:
                    _keep_mta()
                    _mta = True
                _grabber = Grabber(hwnd)
                _grabber.look, _grabber.changed = look, 0.0
                _fails[0] = 0                 # a new capture gets the full WAIT for its first frames
                _last_good[0] = time.time()
            # while it's failing, don't hold every tick up for the full WAIT (the old way still has to run)
            img = _grabber.grab(WAIT if _fails[0] < 3 else SHORT_WAIT)
            now = time.time()
            if img is not None:
                stats["grabs"] += 1
                _last_good[0] = now
                _fails[0] = 0
            else:
                _fails[0] += 1
                last_reason = _grabber.why
                if now - _last_good[0] > STALE:
                    # Dec 21 (desktop): after the screen went off, the capture stopped handing over frames
                    # without any error and never started again, so the helper was stuck on PrintWindow
                    # for hours. Set it up afresh (at most every STALE s) - that brings it back.
                    _grabber.close()
                    _grabber = None
                    _last_good[0] = now
            return img
        except Exception as e:
            last_error = f"{type(e).__name__}: {e}"
            _bad_until = time.time() + RETRY
            try:
                if _grabber:
                    _grabber.close()
            except Exception:
                pass
            _grabber = None
            return None


def look(hwnd, read, boxes=None):
    """read(View) on the newest frame -> (its answer,), or None if there's no fresh frame or no running
    capture (grab() sets that up and repairs it; use it then). Costs ~1/10 of grab() at 4K."""
    with _lock:
        if _grabber is None or _grabber.hwnd != hwnd or time.time() < _bad_until or _look(hwnd) != _grabber.look:
            return None
        try:
            got = _grabber.grab(SHORT_WAIT, read, boxes)
        except Error:
            return None
        if got is not None:
            _last_good[0] = time.time()
        return got
