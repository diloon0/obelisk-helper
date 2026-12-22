"""Notices when the game opened on the wrong save (asked for Dec 21: after a Windows restart the
auto-started game came up on a fresh save, not your cloud save, and the helper played on it).

How: your gem count only drops a lot when you spend gems while playing. So the first gem count
read after the game (re)opens - or after the helper starts - is compared with the last one from
before (data/gems.csv). If it's under a fifth of that, the game is on some other save: the helper
stops clicking and tells you. It carries on by itself once the gem count is back (you reloaded
your cloud save in the game's settings), or when you press Start to say "this save is fine".

After the helper itself started the game ("Keep the game open"), it is stricter: it doesn't click
at all until a gem count has confirmed the save, and tells you if none could be read in 10 minutes.
It never touches the game's save menus."""
import csv
import os

MIN_REF = 200        # only compare when the save had at least this many gems
DROP = 0.2           # a first count under 20% of the save's = a different save
BACK = 0.5           # counts from 50% of the save's on = your save is back
CONFIRM_WAIT_S = 600 # after the helper started the game: how long to wait for a gem count


def last_gems(path):
    """The last gem count in data/gems.csv, or None."""
    try:
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for r in reversed(rows):
            if str(r.get("gems", "")).strip().isdigit():
                return int(r["gems"])
    except (OSError, ValueError, csv.Error):
        pass
    return None


class SaveCheck:
    def __init__(self, ref=None, now=0.0):
        self.ref = ref            # the save's gem count (last good reading)
        self.armed = True         # the next gem count is the first since a (re)open
        self.strict = False       # don't click until that count has come in
        self.armed_at = now
        self.held = False         # stopped: looks like the wrong save
        self.why = ""

    def arm(self, now, strict=False):
        """The game just (re)opened. strict: the helper started it itself."""
        if self.held:
            return
        self.armed, self.armed_at = True, now
        self.strict = self.strict or strict

    def blocking(self):
        """True while the helper must not click the game."""
        return self.held or (self.armed and self.strict)

    def status(self):
        if self.held:
            return "Stopped: the game looks like it's on a different save - see the log"
        return "Waiting for the gem count to make sure the game opened on your save"

    def accept(self):
        """You pressed Start while stopped: this save is fine. -> line for the log."""
        if not self.held:
            return None
        self.held = self.armed = self.strict = False
        self.ref = None                      # the next count becomes the save's count
        return "OK - carrying on with the save the game is on now."

    def gems(self, g, now):
        """A confirmed gem count. -> (line for the log or None, True if it just stopped)."""
        if self.held:
            if self.ref and g >= self.ref * BACK:
                self.held = self.armed = self.strict = False
                self.ref = g
                return f"The gem count is back to {g:,} - your save is loaded again, carrying on.", False
            return None, False
        if self.armed and self.ref and self.ref >= MIN_REF and g < self.ref * DROP:
            self.held = True
            self.why = (f"The game shows {g:,} gems, but your save had {self.ref:,}. It probably opened on a "
                        "fresh save instead of your cloud save, so I've stopped clicking. Please load your cloud "
                        "save in the game's settings - I'll carry on by myself once the gems are back. "
                        "(If this save is right, press Start.)")
            return self.why, True
        msg = None
        if self.armed and self.strict:
            msg = f"The gem count ({g:,}) matches your save - carrying on."
        self.armed = self.strict = False
        self.ref = g
        return msg, False

    def overdue(self, now):
        """After the helper started the game: no gem count for CONFIRM_WAIT_S. -> (line, True) once."""
        if not (self.armed and self.strict and not self.held) or now - self.armed_at < CONFIRM_WAIT_S:
            return None, False
        self.held = True
        self.why = (f"The game was started {CONFIRM_WAIT_S // 60} min ago, but I still can't read the gem count, so "
                    "I can't tell whether it opened on your save. I'm not clicking until you take a look. "
                    "(Press Start once it's on your save.)")
        return self.why, True
