"""Waits while the helper is closed, after the pink button ("Kaitlin has permission to click this button ...").

The computer is shared: Kaitlin closes the game and the helper with that button to play their own games. This small
program is all that's left running then. It never touches the game. It brings the helper back
  - after IDLE_S without anybody using the computer (mouse, keyboard, controller, or a full-screen program in front),
    but first a window counts down COUNT_S s, with "Not now" on it. Any use of the computer also counts as "not now";
  - when "Open the helper" is tapped in the phone app.
It ends as soon as the helper is open, whoever opened it. It isn't in Startup: after a restart of Windows everything opens
as usual.
While data/stay_closed.json names a later day ({"until": "2027-01-04"}: closed until that day begins), nothing opens by itself:
no countdown, and at sign-in the helper starts this program instead of itself. By hand and by phone still work. Phone access, lockdown and the work-hours lock's watcher are the helper's own (phone.py, worklock.py).
"""
import ctypes, ctypes.wintypes as wt, datetime, json, os, sys, time
import tkinter as tk
import notify, phone, worklock

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "data", "closed.json")        # written by the helper as it closes
HOLD = os.path.join(HERE, "data", "stay_closed.json")     # optional: nothing opens by itself before this day
LOGFILE = os.path.join(HERE, "obelisk_helper.log")
HELPER, WAITING = "Local\\ObeliskHelperApp", "Local\\ObeliskHelperWaiting"
IDLE_S = 2 * 3600.0
COUNT_S = 120
SIGN_IN_S = 600.0           # s after signing in to Windows in which the helper was started by Startup, not by hand
FRESH_S = 300.0             # s: a close this recent is told to the phone; an older one was
OPEN_WAIT = 90.0            # s for the helper to open before it's tried again
PINK, PINKER, INK = "#ff7ac1", "#ff2f93", "#2b0018"
SAVED = {"done": "The save was uploaded to the cloud first.", "no game": "The game was already closed."}      # everything else: it wasn't
u, k32 = ctypes.windll.user32, ctypes.WinDLL("kernel32", use_last_error=True)
k32.OpenMutexW.restype = k32.CreateMutexW.restype = wt.HANDLE
k32.CloseHandle.argtypes = [wt.HANDLE]
u.GetForegroundWindow.restype = u.MonitorFromWindow.restype = wt.HWND
u.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
u.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]


def running(name):
    """Is the program that holds this mutex running?"""
    h = k32.OpenMutexW(0x00100000, False, name)
    if h:
        k32.CloseHandle(h)
    return bool(h)


# ---------------------------------------------------------------- staying closed until a day
class _Session(ctypes.Structure):        # WTSINFOW
    _fields_ = [("state", wt.DWORD), ("id", wt.DWORD), ("counts", wt.DWORD * 6), ("station", wt.WCHAR * 32), ("domain", wt.WCHAR * 17),
                ("user", wt.WCHAR * 21), ("connect", ctypes.c_int64), ("disconnect", ctypes.c_int64), ("input", ctypes.c_int64),
                ("logon", ctypes.c_int64), ("now", ctypes.c_int64)]


def signed_in_for():
    """s since signing in to Windows; None when Windows doesn't say."""
    try:
        wts = ctypes.WinDLL("wtsapi32")
        p, n = ctypes.c_void_p(), wt.DWORD()
        if not wts.WTSQuerySessionInformationW(None, wt.DWORD(0xFFFFFFFF), 24, ctypes.byref(p), ctypes.byref(n)):
            return None
        try:
            s = ctypes.cast(p, ctypes.POINTER(_Session)).contents
            return (s.now - s.logon) / 1e7 if n.value >= ctypes.sizeof(_Session) and s.logon else None
        finally:
            wts.WTSFreeMemory(p)
    except OSError:
        return None


def held(now, path=None):
    """The time until which nothing opens by itself, or None."""
    try:
        with open(path or HOLD, encoding="utf-8") as f:
            t = datetime.datetime.strptime(json.load(f)["until"], "%Y-%m-%d").timestamp()
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return t if now < t else None


def instead(now, path=None, signed_in=signed_in_for, here=lambda: running(WAITING)):
    """The helper is starting: should it leave this program running and stay closed? Only when Startup started it."""
    if held(now, path) is None or here():
        return False
    s = signed_in()
    return s is not None and s < SIGN_IN_S


# ---------------------------------------------------------------- is anybody using the computer?
class _Input(ctypes.Structure):
    _fields_ = [("size", wt.UINT), ("tick", wt.DWORD)]


class _Pad(ctypes.Structure):
    _fields_ = [("packet", wt.DWORD), ("rest", ctypes.c_byte * 12)]


class _Monitor(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("all", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]


def quiet_for():
    """s since the last mouse or keyboard input."""
    i = _Input(ctypes.sizeof(_Input), 0)
    if not u.GetLastInputInfo(ctypes.byref(i)):
        return 0.0
    return ((k32.GetTickCount() - i.tick) & 0xFFFFFFFF) / 1000


_xinput = [None]


def pads():
    """A number per connected controller that changes when it's touched."""
    if _xinput[0] is None:
        _xinput[0] = False
        for dll in ("xinput1_4", "xinput9_1_0"):
            try:
                _xinput[0] = ctypes.WinDLL(dll)
                break
            except OSError:
                pass
    if not _xinput[0]:
        return ()
    out, p = [], _Pad()
    for n in range(4):
        if _xinput[0].XInputGetState(n, ctypes.byref(p)) == 0:
            out.append((n, p.packet))
    return tuple(out)


def full_screen():
    """Does the window in front fill its whole screen without a title bar (a game, a film)? The desktop itself doesn't count."""
    h = u.GetForegroundWindow()
    if not h:
        return False
    name = ctypes.create_unicode_buffer(64)
    u.GetClassNameW(wt.HWND(h), name, 64)
    if name.value in ("Progman", "WorkerW", "Shell_TrayWnd") or (u.GetWindowLongW(h, -16) & 0x00C00000) == 0x00C00000:
        return False
    r, m = wt.RECT(), _Monitor(size=ctypes.sizeof(_Monitor))
    if not u.GetWindowRect(wt.HWND(h), ctypes.byref(r)) or not u.GetMonitorInfoW(wt.HMONITOR(u.MonitorFromWindow(h, 2)), ctypes.byref(m)):
        return False
    a = m.all
    return r.left <= a.left and r.top <= a.top and r.right >= a.right and r.bottom >= a.bottom


class Usage:
    """When the computer was last used."""

    def __init__(self, now, quiet=quiet_for, pads=pads, full=full_screen):
        self.quiet, self.pads, self.full = quiet, pads, full
        self.last, self.seen, self.look = now, None, now

    def step(self, now):
        if now - self.look > 60 or now < self.look:      # the PC was asleep, or its clock was set: count from now
            self.last = now
        self.look = now
        p = self.pads()
        if self.full() or (self.seen is not None and p != self.seen):
            self.last = now
        self.seen = p
        self.last = max(self.last, min(now, now - self.quiet()))
        return self.last


class Plan:
    """What to do each second: None, "count" (show the countdown), "stop" (take it away again) or "open"."""

    def __init__(self, now, idle=IDLE_S, count=COUNT_S):
        self.idle, self.count, self.since, self.until, self.opened = idle, count, now, None, None

    def not_now(self, now):
        self.since, self.until = now, None

    def step(self, now, last, asked, hold=False):
        if self.opened is not None:
            if now - self.opened < OPEN_WAIT:
                return None
            self.opened, self.since = None, now           # it didn't open: wait for another reason to try
        if asked:
            self.until, self.opened = None, now
            return "open"
        if hold:                                          # only by hand or by phone
            if self.until is not None:
                self.not_now(now)
                return "stop"
            return None
        if self.until is not None:
            if last > self.until - self.count + 1:        # somebody is there after all
                self.not_now(now)
                return "stop"
            if now >= self.until:
                self.until, self.opened = None, now
                return "open"
            return None
        if now - max(last, self.since) >= self.idle:
            self.until = now + self.count
            return "count"
        return None


# ---------------------------------------------------------------- the program
def log(text):
    try:
        with open(LOGFILE, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now():%H:%M:%S}] {text}\n")
    except OSError:
        pass


def fresh(d, now):
    """Was it closed just now? (After a restart of Windows the phone isn't told again.)"""
    return 0 <= now - d.get("t", 0) < FRESH_S


def message(d):
    """The one notification: (title, text)."""
    text = SAVED.get(d.get("save"), "The save couldn't be uploaded first. The game's own cloud save is at most half an hour older"
                     if d.get("auto") is not False else "The save couldn't be uploaded first, and the game's cloud auto-save is off")
    text = text if text.endswith(".") else text + "."
    return "Kaitlin closed the helper and the game", text + ("" if d.get("gone", True) else " The game's window didn't close.")


def open_helper():
    os.startfile(notify.SHORTCUT)


class Waiting:
    def __init__(self, root, ph, state, opener=open_helper, usage=None, plan=None, here=lambda: running(HELPER), hold=held):
        now = time.time()
        self.hold = hold
        self.root, self.phone, self.opener, self.here = root, ph, opener, here
        self.usage, self.plan, self.win = usage or Usage(now), plan or Plan(now), None
        ph.closed = {"since": state.get("t", now), "used": now, "until": hold(now)}
        self.done = False

    def step(self):
        now = time.time()
        if self.here():
            self.done = True
            self.hide()
            return
        last = self.usage.step(now)
        asked, self.phone.open_asked = self.phone.open_asked, False
        until = self.hold(now)
        self.phone.closed = {**self.phone.closed, "used": last, "until": until, "opening": self.plan.opened is not None}
        what = self.plan.step(now, last, asked, until is not None)
        if what == "count":
            self.show()
        elif what == "stop":
            self.hide()
        elif what == "open":
            self.hide()
            log("Opening the helper: " + ("asked for on the phone." if asked else "nobody has used the computer for a while."))
            self.phone.closed = {**self.phone.closed, "opening": True}
            try:
                self.opener()
            except OSError as e:
                log(f"Couldn't open the helper: {e!r}")
        if self.win and self.plan.until:
            self.left.configure(text=f"in {max(0, int(self.plan.until - now))} seconds")

    def not_now(self):
        self.plan.not_now(time.time())
        self.hide()

    def hide(self):
        if self.win:
            self.win.destroy()
            self.win = None

    def show(self):
        w = self.win = tk.Toplevel(self.root, bg="#1e1f24", padx=28, pady=22)
        w.title("Obelisk Helper")
        w.attributes("-topmost", True)
        w.protocol("WM_DELETE_WINDOW", self.not_now)
        say = lambda t, size, **k: tk.Label(w, text=t, bg="#1e1f24", fg="#e8e8ea", font=("Segoe UI Semibold", size), **k)      # noqa: E731
        say("Nobody seems to be using the computer.", 14).pack()
        say("The game and the Obelisk Helper open again", 12).pack(pady=(8, 0))
        self.left = say("", 16)
        self.left.pack(pady=(2, 14))
        tk.Button(w, text="Not now", command=self.not_now, bg=PINK, activebackground=PINKER, fg=INK, relief="flat",
                  font=("Segoe UI Semibold", 18), padx=40, pady=10).pack(fill="x")
        w.update_idletasks()
        w.geometry(f"+{(w.winfo_screenwidth() - w.winfo_reqwidth()) // 2}+{(w.winfo_screenheight() - w.winfo_reqheight()) // 3}")


def main():
    k32.CreateMutexW(None, False, WAITING)
    if ctypes.get_last_error() == 183:
        return
    t0 = time.time()
    while running(HELPER):                               # it's still closing
        if time.time() - t0 > 60:
            return
        time.sleep(0.3)
    try:
        with open(STATE, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    try:
        with open(os.path.join(HERE, "settings.json"), encoding="utf-8") as f:
            settings = json.load(f)
    except (OSError, ValueError):
        settings = {}
    u.SetProcessDPIAware()
    root = tk.Tk()
    root.withdraw()
    ph = phone.Phone(os.path.join(HERE, "data"), log)
    w = Waiting(root, ph, state)
    ph.start()
    until = held(time.time())
    if until:
        log(f"The helper stays closed until {datetime.datetime.fromtimestamp(until):%b %d}, unless it's opened by hand or from the phone.")
    if fresh(state, time.time()) and not ph.locked(time.time()):
        ph.push.send(*message(state))
    if settings.get("work_lock", False):
        worklock.run_in_background(worklock.Watch(os.path.join(HERE, "data", "worklock.json")), log,
                                   lambda t: notify.send("Work-hours lock", t), lambda: w.done)

    def tick():
        w.step()
        if w.done:
            ph.stop()
            root.destroy()
        else:
            root.after(1000, tick)
    tick()
    root.mainloop()


if __name__ == "__main__":
    main()
