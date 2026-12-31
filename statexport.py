"""Saves the game's own stats about three times a day (Dylan, Dec 31): Main menu -> Stats -> the end of the page ->
"Export Stats To JSON", twice (it turns orange first). The game puts them on the clipboard; they go into a text file, named and laid out like the ones
Dylan pasted by hand, and what was on the clipboard before is put back.

Google Play Games only passes them on to Windows while the game is the front window. So this waits until nobody is at the
computer, brings the game to the front for those seconds, and then the window that was there before (front.py).
When the game has been open for long, Play Games loses track of that, and nothing comes even with the game in front (its log,
Service.log: "Emulator window is not foreground. Ignoring Android clipboard change."). Closing and reopening the game helps - the
helper may do that itself for the stats (Dylan, Dec 31), at most three times in 24 hours: app.Engine.restart_for_stats. It closes
all of Google Play Games: with only the game closed, its Android engine stayed as it was (it had run since Dec 28), and the game
came back ignoring every tap and click."""
import datetime, json, os, re, time
import clipboard, front

HERE = os.path.dirname(os.path.abspath(__file__))
OWN = os.path.join(os.path.expanduser("~"), "Documents", "Games", "Obeleesk miner", "Stat exports")      # where Dylan keeps them
EVERY = 8 * 3600.0
AGAIN = {"nothing": 2 * 3600.0, "old": 2 * 3600.0, "clipboard": 600.0, "front": 1800.0}      # s until another try; anything else:
AGAIN_ELSE = 600.0
RESTARTS, DAY = 3, 86400.0     # so many at most in so long
HANDS_OFF = 300.0            # s without mouse or keyboard before it starts (as in event_collector.LEFT_ALONE: from then on a game in
                             # front isn't in use): the clipboard and the front window are the game's for a moment
NAME = "Idle Obelisk Miner Stats %m-%d-%y_%H-%M"
FAILED = {"closed": "couldn't open the game's Stats page", "no button": "couldn't find the Export button on the Stats page",
          "no answer": "the Export button didn't react",
          "nothing": "the game exported its stats, but Google Play Games didn't pass them on to Windows, as happens when the game has "
                     "been open for long",
          "front": "the game's window can't come to the front right now",
          "old": "the game copied stats with the wrong time on them, so I didn't save those",
          "clipboard": "the clipboard was in use, so I left it alone", "file": "couldn't write the file"}


def folder():
    return OWN if os.path.isdir(OWN) else os.path.join(HERE, "data", "stat_exports")


def newest(where):
    """When the newest export in a folder was made, by its name (your own count too), or 0."""
    best = 0.0
    for n in os.listdir(where) if os.path.isdir(where) else ():
        m = re.fullmatch(r"Idle Obelisk Miner Stats (\d+-\d+-\d+_\d+-\d+)\.txt", n)
        try:
            best = max(best, datetime.datetime.strptime(m[1], "%m-%d-%y_%H-%M").timestamp()) if m else best
        except ValueError:
            pass
    return best


def stats(text):
    """The export as a dict, or None if the text is anything else."""
    if not text or not text.lstrip().startswith("{"):
        return None
    try:
        d = json.loads(text)
    except ValueError:
        return None
    return d if isinstance(d, dict) and isinstance(d.get("stats"), dict) and len(d["stats"]) > 50 else None


def made(d):
    """When the game says it made them (days since Dec 30, 1899, in UTC), or None."""
    t = d.get("time")
    return (t - 25569) * 86400 if isinstance(t, (int, float)) else None


class StatExport:
    def __init__(self, log, where=None, file=None):
        self.log, self.where, self.file = log, where or folder(), file or os.path.join(HERE, "data", "stats_export.json")
        self.restarts, self.tried = [], False                        # when; was there one since the last good export?
        self.want = False                  # should the game be restarted now?
        try:
            with open(self.file, encoding="utf-8") as f:
                d = json.load(f)
            self.restarts, self.tried = [float(t) for t in d["restarts"]], bool(d["tried"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.next = newest(self.where) + EVERY
        self.failing = False               # since the last one that worked: said once

    def due(self, now):
        return now >= self.next or self.next > now + EVERY + 3600      # (the clock was set back)

    def reopened(self, now):
        """The game was closed and opened again: its button should work now. (Half a minute for it to load.)"""
        if self.failing:
            self.next = now + 30

    def keep(self):
        try:
            os.makedirs(os.path.dirname(self.file), exist_ok=True)
            with open(self.file, "w", encoding="utf-8") as f:
                json.dump({"restarts": self.restarts, "tried": self.tried}, f)
        except OSError:
            pass

    def may_restart(self, now):
        self.restarts = [t for t in self.restarts if 0 <= now - t < DAY]
        return len(self.restarts) < RESTARTS

    def restarted(self, now):
        self.restarts, self.tried, self.failing, self.next = [*self.restarts, now], True, True, now + 1800
        self.keep()

    def step(self, now, nav):
        """One export (~5 s). Leaves the game on the plain mining screen."""
        was, n, text = None, 0, None

        def before():
            nonlocal was, n
            was, n = clipboard.take(), clipboard.number()
            return was is not None

        def got():
            nonlocal text
            if clipboard.number() != n:
                t = clipboard.text()
                text = t if stats(t) else None
            return text
        self.next = now + AGAIN_ELSE       # (also if you start using the game in the middle of it)
        yours = front.now()
        try:
            word = nav.export_stats(before, got) if front.bring(nav.top) else "front"
        finally:
            if was is not None and (text or got()):
                clipboard.give(was, text)
            if yours and yours != nav.top and front.now() == nav.top:
                front.bring(yours)
        if word == "front":
            self.next = now + AGAIN[word]
            self.log(f"Stats export: {FAILED[word]}. Trying again in 30 minutes.")
            return
        nav.home()
        if word == "done":
            word = self.save(text, time.time())
        if word == "done":
            self.failing = self.tried = False
            self.keep()
            return
        self.want = word == "nothing" and not self.tried and self.may_restart(now)
        if self.want:
            return
        if word == "nothing" and self.tried:       # not even that helped: from the start again with the next export
            self.tried = False
            self.keep()
            wait_s = EVERY
        else:
            wait_s = AGAIN.get(word, AGAIN_ELSE)
        self.next = now + wait_s
        wait = round((self.next - now) / 60)
        self.log("Stats export: " + ("still no luck, " if self.failing else "") + FAILED[word]
                 + f". Trying again in {f'{wait // 60} hours' if wait >= 120 else f'{wait} minutes'}.")
        self.failing = self.failing or word != "clipboard"

    def save(self, text, now):
        d = stats(text)
        t = made(d)
        if t is not None and abs(t - now) > 3600:
            return "old"
        name = datetime.datetime.fromtimestamp(now).strftime(NAME)
        try:
            os.makedirs(self.where, exist_ok=True)
            with open(os.path.join(self.where, name + ".txt"), "w", encoding="utf-8", newline="\r\n") as f:
                f.write(name + "\n" + "-" * 61 + "\n" + text)
        except OSError:
            return "file"
        self.next = now + EVERY
        self.log(f"Stats export: saved {len(d['stats'])} stats in \"{name}.txt\" ({self.where}).")
        return "done"
