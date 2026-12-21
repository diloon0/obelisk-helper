"""Keeps the game open on a computer left running on its own (the home desktop, asked for Dec 21).

Off unless "Keep the game open" is ticked (settings: keep_game_open). Then, once nobody has used the
computer for the "away" time:
  - if the game's window has been gone for GONE_S, it starts the game the way Play Games' own
    Start-menu shortcut does (a googleplaygames:// link), and tries again every RETRY_S if the window
    doesn't come back;
  - if the game is minimised, it un-minimises it without taking the focus (the helper can't see a
    minimised game).
It never clicks anything. "Used the computer" is any mouse or keyboard input on the whole computer
(Parsec and remote desktop input count too), so a game you closed while sitting there stays closed
until you've walked away."""
import ctypes
import ctypes.wintypes as wt
import os

LAUNCH_URL = "googleplaygames://launch/?id=com.checkbox.minershminer&lid=1&pid=1"
GONE_S = 120          # the window has to be missing this long before a start
RETRY_S = 600         # between starts that didn't bring the window back
RESTORE_EVERY_S = 60  # between un-minimise tries

u = ctypes.windll.user32
k32 = ctypes.windll.kernel32
SW_SHOWNOACTIVATE = 4


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


def computer_idle_s():
    """Seconds since the last mouse or keyboard input anywhere on this computer."""
    li = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not u.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    return ((k32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0


def start_game():
    os.startfile(LAUNCH_URL)          # same as double-clicking the game's shortcut


def restore(top):
    """Un-minimises the window without bringing it to the front. -> True if it was minimised."""
    if not u.IsIconic(top):
        return False
    u.ShowWindow(top, SW_SHOWNOACTIVATE)
    return True


class Keeper:
    """Call missing() on each look that finds no game window, seen() on each that does, and
    minimised() when the window is there but can't be pictured. Each returns a line for the log, or None."""

    def __init__(self, launch=start_game, idle=computer_idle_s, unminimise=restore):
        self.launch, self.idle, self.unminimise = launch, idle, unminimise
        self.gone_since = None
        self.last_start = -1e9
        self.starts = 0
        self.last_restore = -1e9

    def seen(self, now):
        msg = None
        if self.starts:
            mins = (now - self.gone_since) / 60 if self.gone_since is not None else 0
            msg = f"The game is back after {self.starts} start{'s' if self.starts > 1 else ''} ({mins:.0f} min closed)."
        self.gone_since, self.starts = None, 0
        return msg

    def missing(self, now, away_s):
        if self.gone_since is None:
            self.gone_since = now
        if now - self.gone_since < GONE_S or now - self.last_start < RETRY_S:
            return None
        if self.idle() < away_s:
            return None
        self.last_start = now
        self.starts += 1
        try:
            self.launch()
        except Exception as e:
            return f"Couldn't start the game through Google Play Games: {e!r}"
        if self.starts == 1:
            return (f"The game was closed for {(now - self.gone_since) / 60:.0f} min - "
                    "started it through Google Play Games.")
        return f"The game still isn't open - started it again (try {self.starts})."

    def minimised(self, now, top, away_s):
        if now - self.last_restore < RESTORE_EVERY_S or self.idle() < away_s:
            return None
        self.last_restore = now
        try:
            if self.unminimise(top):
                return "The game was minimised - un-minimised it (it stays behind other windows)."
        except Exception as e:
            return f"Couldn't un-minimise the game: {e!r}"
        return None
