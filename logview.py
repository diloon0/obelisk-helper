"""Which log lines show in the small log at the bottom of the window. Every line still goes to
obelisk_helper.log; this only picks the few worth seeing at a glance (asked for Dec 18): the wave each
run ended on, changes in gems, stats reads and what changed, why a chime played, and things that went wrong."""
import re

# wanted lines
SHOW = re.compile("|".join([
    r"^(Run|Normal-mode run) ended on wave",
    r"^Gems: .*\(",                                   # only when the count changed
    r"^F9:",                                          # you pressed it: did it save?
    r"^Collector (started|paused)",
    r"^The mine (reached|is already in) the ",
    r"^(Firing all the bombs|Claiming the Store's Freebie) now",     # you pressed the button
    r"^Auto replays: ",                               # reached their limit
    r"^Will read your (stats|snowflake upgrades|refinery upgrades) in a moment",   # you pressed the button...
    r"^(New build #|Stats checked \()",                 # ...and what it found (changes, or none)
    r"^Snowflake upgrade levels (checked|read from the game)|^Read \d of 7 snowflake upgrade levels",
    r"^Refinery upgrades (checked|changed|recorded)",
    r"^Read your stats once first",                    # the answer to "Mark a change"
    r"^The game (was closed|still isn't open|is back|was minimised)",   # "Keep the game open" did something
    r"^Lootbug: (bought|tapped Buy All)",               # gems spent on a lootbug offer
    r"^Work-hours lock",
    r"^Freebies are paused",
]))

# routine lines, even where they're worded like a problem or tagged as a warning
HIDE = re.compile("|".join([
    r"^Gems: ",
    r"^(Deep enemy|Enemy) stats",
    r"^Caught |^A shooting star |^Shooting star: |^Something big and blue",
    r"^Rainbow floor spotted|^The rainbow floor spotted",
    r"^Floor bomber: (the rainbow floor is still|you were using|the bombed floor cleared)",
    r"^Floor bomber fired: .*trying the careful way",
    r"got selected on try|probably none left|didn't ask to confirm a single",
    r"^\u26a0 .* went down by .*you probably spent",
    r"^\u26a0 (Max health went up|A pet levelled up)",   # these stay in the warning strip above the log
    r"^Snowflakes dropped by|^Ignored a |^Not read this time|^Pet levels corrected",
    r"this time - will try again shortly|from the Seasonal panel this time",
    r"^You (clicked|hadn't clicked) the game",
    r"^The game is off the event's Fight view",        # if it stays off, a warning follows
    r"popup didn't show - will look again",
    r"couldn't confirm it was claimed|^The Store closed while",
    r"^An ore didn't finish",
    r"^Star farming: not on the ",
    r"\(dry run|\(test copy",
]))

TROUBLE = re.compile(r"\b(error|couldn't|can't|won't|failed|didn't|isn't|stuck)\b", re.I)
REPEAT_S = 1800          # the same problem again within this long isn't shown again


class Picker:
    def __init__(self):
        self.last = {}

    def shows(self, msg, tag, now):
        if tag == "chime":
            return True
        if SHOW.search(msg):
            return True
        if HIDE.search(msg):
            return False
        if tag != "warn" and not TROUBLE.search(msg):
            return False
        key = re.sub(r"[\d,.]+", "#", msg)            # the same problem, whatever its numbers
        if now - self.last.get(key, -1e9) < REPEAT_S:
            return False
        self.last[key] = now
        return True
