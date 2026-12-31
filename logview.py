"""Which log lines show in the small log at the bottom of the window. Every line still goes to
obelisk_helper.log; this only picks the few worth seeing at a glance (asked for Dec 18): changes in gems,
what you asked it to do, why a chime played, and things that went wrong."""
import re

# wanted lines
SHOW = re.compile("|".join([
    r"^Gems: .*\(",                                   # only when the count changed
    r"^F9:",                                          # you pressed it: did it save?
    r"^Helper (started|paused)",
    r"^The mine (reached|is already in) the ",
    r"^(Firing all the bombs|Claiming the Store's Freebie) now",     # you pressed the button
    r"^The game (was closed|still isn't open|is back|was minimised)",   # "Keep the game open" did something
    r"^Lootbug: (bought|tapped Buy All|couldn't see|.* is on offer, but)",               # gems spent on a lootbug offer
    r"^Work-hours lock",
    r"^Stats export: .*(restarting|left it open|left the game open|close|start the game)",
    r"^Freebies are paused",
]))

# routine lines, even where they're worded like a problem or tagged as a warning
HIDE = re.compile("|".join([
    r"^Gems: ",
    r"^Caught |^A shooting star |^Shooting star: |^Something big and blue",
    r"^Rainbow floor spotted|^The rainbow floor spotted",
    r"^Floor bomber: (the rainbow floor is still|you were using|the bombed floor cleared)",
    r"^Floor bomber fired: .*trying the careful way",
    r"got selected on try|probably none left|didn't ask to confirm a single",
    r"^Stats export: (saved|still no luck|the clipboard|the game's window)",
    r"^You (clicked|hadn't clicked) the game",
    r"^The game isn't on the plain mining screen",     # if it stays off, a warning follows
    r"popup didn't show - will look again",
    r"couldn't confirm it was claimed|^The Store closed while",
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
