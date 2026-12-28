"""Keeps the game open on a computer left running on its own (the home desktop, asked for Dec 21).

Off unless "Keep the game open" is ticked (settings: keep_game_open). Then, whenever you aren't in the game:
  - if the game's window has been gone for GONE_S, it starts the game the way Play Games' own
    Start-menu shortcut does (a googleplaygames:// link), and tries again every RETRY_S if the window
    doesn't come back;
  - if the game is minimised, it un-minimises it without taking the focus (the helper can't see a
    minimised game);
  - if the game's window isn't maximised (Play Games opens it at a smaller size), it maximises it -
    the number reader is tuned for a maximised window. It never minimises it.
It never clicks anything. A game you close yourself is started again too: pause the helper first (Dec 23)."""
import ctypes
import os
import time

LAUNCH_URL = "googleplaygames://launch/?id=com.checkbox.minershminer&lid=1&pid=1"
GONE_S = 120          # the window has to be missing this long before a start
RETRY_S = 600         # between starts that didn't bring the window back
RESTORE_EVERY_S = 60  # between un-minimise tries
MAXIMISE_EVERY_S = 30 # between maximise tries

u = ctypes.windll.user32
SW_SHOWNOACTIVATE = 4
SW_MAXIMIZE = 3       # = SW_SHOWMAXIMIZED


def start_game():
    os.startfile(LAUNCH_URL)          # same as double-clicking the game's shortcut


def maximise(top):
    """Maximises the window if it's shown at a smaller size. -> True if it's maximised afterwards."""
    if u.IsIconic(top):                  # minimised: restore() handles that first
        return False
    if not u.IsZoomed(top):
        u.ShowWindow(top, SW_MAXIMIZE)
    return bool(u.IsZoomed(top))


def restore(top):
    """Un-minimises the window without bringing it to the front. -> True if it was minimised."""
    if not u.IsIconic(top):
        return False
    u.ShowWindow(top, SW_SHOWNOACTIVATE)
    return True


def close(top, there=lambda top: bool(u.IsWindow(top)), ask=lambda top: u.PostMessageW(top, 0x0010, 0, 0),      # WM_CLOSE
          sleep=time.sleep, wait=20.0):
    """Closes the game the way its X does, for the pink button. -> True once its window is gone."""
    for n in range(int(wait / 0.25)):
        if not there(top):
            return True
        if n in (0, int(wait / 0.5)):        # asked again once, halfway
            ask(top)
        sleep(0.25)
    return not there(top)


class Keeper:
    """Call missing() on each look that finds no game window, seen() on each that does, and
    minimised() when the window is there but can't be pictured. Each returns a line for the log, or None."""

    def __init__(self, launch=start_game, unminimise=restore, maximise=maximise,
                 is_max=lambda top: bool(u.IsZoomed(top))):
        self.launch, self.unminimise = launch, unminimise
        self.maximise, self.is_max = maximise, is_max
        self.last_max_try = -1e9
        self.max_failed = False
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

    def missing(self, now):
        if self.gone_since is None:
            self.gone_since = now
        if now - self.gone_since < GONE_S or now - self.last_start < RETRY_S:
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

    def minimised(self, now, top):
        if now - self.last_restore < RESTORE_EVERY_S:
            return None
        self.last_restore = now
        try:
            if self.unminimise(top):
                return "The game was minimised - un-minimised it (it stays behind other windows)."
        except Exception as e:
            return f"Couldn't un-minimise the game: {e!r}"
        return None

    def check_maximised(self, now, top):
        """Call when the game's window is there and pictured. Maximises it if it isn't (at most every
        MAXIMISE_EVERY_S). -> line for the log, or None."""
        if now - self.last_max_try < MAXIMISE_EVERY_S:
            return None
        try:
            if self.is_max(top):
                self.max_failed = False
                return None
        except Exception:
            return None
        self.last_max_try = now
        try:
            ok = self.maximise(top)
        except Exception as e:
            ok, err = False, e
        else:
            err = None
        if ok:
            self.max_failed = False
            return "The game's window wasn't maximised - maximised it (the number reader needs that size)."
        if self.max_failed:
            return None                      # said so already
        self.max_failed = True
        return ("The game's window isn't maximised and I couldn't maximise it" + (f" ({err!r})" if err else "")
                + " - please maximise it.")
