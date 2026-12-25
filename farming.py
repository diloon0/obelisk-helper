"""The farming task list: farm, check, and either keep farming or go on to the next task.

A task is a small dict:
  kind     level | gold | ore | bar | vein | star | contracts
  item     the ore, bar, vein or star (not for level, gold and contracts)
  floor    where to farm; None = it finds the floor itself: an ore, bar or vein's own floors (it stays put if
           the mine is already on one, else goes to the deepest), a star's, a contract's. Level and gold: stays
  bombing  none | auto | rainbow       (one choice: autobombing and rainbow bombing never run together)
  bomb     which bomb to autobomb with (a key of readers.BOMB_NAMES)
  goal     the number to reach
  count    total = have this many in all; more = this many more than when the task started
           (contracts: done = this many more contracts completed; number = reaching this contract's number;
           points = contract points in all)

While a task bombs rainbow floors, the drones are set to pause on G.Rainbow floors; in every other task
they never pause (nothing would bomb the floor they'd be waiting on). Drones and chain bombs can also be paused
altogether: that's for the veins in SPECIAL only, and every other task sets both going again.

Spending doesn't set you back: when a count is lower after you were in the game than before, that much comes off the
goals for it (spent, lower). Only you can spend, so a count that falls without you in the game changes nothing.

This file only decides. Looking and tapping is done by a `game` object (navigate.Nav, or the pretend
game in tests/test_farming.py). A look that can't be read is None = unknown, never "goal reached".
"""
import json, os, queue, time
import contracts, readers, tracker

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "data", "farm_tasks.json")
SPECIAL = {"Valley Veins": {"floor": 56, "paused": True}}      # Dylan, Dec 24: this floor, drones and chain bombs paused
KINDS = {"level": "Player Level", "gold": "Gold", "ore": "Ore", "bar": "Bar", "vein": "Vein", "star": "Star",
         "contracts": "Contracts"}
BOMBING = {"none": "No bombing", "auto": "Autobomb", "rainbow": "Rainbow floors"}
UNIT = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}
CHEAP = ("level", "gold")            # read from the mining screen, nothing to open

STAR_LOOKS = (5, 12, 25, 60, 150, 1805)      # s past :00 and :30 to look at the stars' floors
FAST, SETUP_EVERY = 15.0, 900.0      # s between looks at level/gold; between checks that the setup still holds
CONTRACT_EVERY = 30.0                # s between looks at the contract number, when no rainbow floor was bombed
CONTRACT_AGAIN = 0.5                 # s that Contracts is closed when its bar filled up; twice as long each time it didn't help
CONTRACT_WATCH = 8.0                 # s after a rainbow bombing that Contracts stays open, for the bars still coming in
GAP_ELSE = (15.0, 60.0)              # the same for goals read in Resources (open for about 0.3 s each time)
RETRY_LOST = 60.0                    # the same while the game shows something unknown: for as long as it takes
RETRY, TRIES = 20.0, 6               # a step that didn't work or couldn't be read: again after 20 s, 6 times
IDLE_LIMIT = {"star": 6 * 3600.0, "contracts": 12 * 3600.0}    # no change at all for this long = stuck (never for level and gold)
IDLE_ELSE = 3 * 3600.0
PACE, PACE_SLOW = 600.0, 3600.0      # the time left is worked out from the last 10 min; 1 h for what comes one at a time
SPENT_GAP = 900.0                    # s of farming at the usual pace that are counted in when working out what you spent
PACE_MIN = 120.0                     # s of counting before there's a first estimate


def items(kind):
    """The choices for a task's item."""
    if kind in ("ore", "bar"):
        return readers.ORES[1] + readers.ORES[2]
    return [v for v in readers.VEINS if v.endswith("Veins")] if kind == "vein" else readers.STARS[1:] if kind == "star" else []


def parse(text):
    """'200m' -> 200000000, '1,500' -> 1500; None if it isn't a number above 0."""
    t = str(text).strip().lower().replace(",", "").replace(" ", "")
    mult = UNIT.get(t[-1:], 1)
    try:
        v = float(t[:-1] if mult != 1 else t) * mult
    except ValueError:
        return None
    return int(round(v)) if 0 < v < 1e18 else None


def short(v):
    """200000000 -> '200m'."""
    for u, k in (("t", 1e12), ("b", 1e9), ("m", 1e6)):
        if v >= k:
            return f"{v / k:.4g}{u}"
    return f"{int(v):,}"


def span(s):
    """17000 -> '4 h 43 min'."""
    m = int(round(s / 60))
    if m < 1:
        return "under a minute"
    d, h, m = m // 1440, m // 60 % 24, m % 60
    return f"{d} d {h} h" if d else f"{h} h {m} min" if h else f"{m} min"


def pace(rate):
    """A rate per second as words: per minute or hour if it's slow."""
    for per, k in (("second", 1), ("minute", 60), ("hour", 3600)):
        if rate * k >= 1 or per == "hour":
            v = rate * k
            return f"{short(v) if v >= 100 else f'{v:.1f}'} per {per}"


def problem(t):
    """Why a task can't be used, or None if it's fine."""
    if t.get("kind") not in KINDS:
        return "choose what to farm"
    if items(t["kind"]) and t.get("item") not in items(t["kind"]):
        return "choose which " + KINDS[t["kind"]].lower()
    if not isinstance(t.get("goal"), (int, float)) or t["goal"] <= 0:
        return "enter a goal number"
    f = t.get("floor")
    if f is not None and not (isinstance(f, int) and 1 <= f <= readers.LAST[2]):
        return f"the floor must be 1 to {readers.LAST[2]}"
    if t.get("bombing", "none") not in BOMBING:
        return "choose the bombing"
    if t.get("bombing") == "auto" and t.get("bomb") not in readers.BOMB_NAMES:
        return "choose the autobomb"
    return None


def title(t):
    """One line describing a task."""
    k, g = t["kind"], short(t["goal"])
    if k == "contracts":
        s = {"done": f"Contracts: complete {g} more", "number": f"Contracts: reach contract {g}"}.get(
            t.get("count"), f"Contracts: reach {g} points")
    elif k in CHEAP:
        s = f"{KINDS[k]}: " + (f"{g} more" if t.get("count") == "more" else f"reach {g}")
    else:
        s = f"{t['item']} {KINDS[k].lower() + 's' if k != 'vein' else ''}".rstrip() + ": " + (
            f"{g} more" if t.get("count") == "more" else f"reach {g}")
    if k not in ("star", "contracts"):
        s += f", floor {t['floor']}" if t.get("floor") else "" if t.get("item") in readers.FLOORS else ", current floor"
    b = t.get("bombing", "none")
    return s + ("" if b == "none" else ", rainbow bombing" if b == "rainbow" else f", autobomb {readers.BOMB_NAMES[t['bomb']]}")


class Farm:
    """The list, where it is, and what to do next. step() does at most one errand (under ~1 s)."""

    def __init__(self, log=print, notify=lambda text: None, path=None):
        self.log, self.notify, self.path = log, notify, path or FILE
        self.on_done = lambda title, then: None      # a task was completed (for the phone)
        self.orders = queue.SimpleQueue()    # what you clicked in the window, done by the helper's own thread
        self.on, self.repeat, self.tasks, self.marks = False, False, [], []
        self.at, self.finished = 0, False
        self.owe_untick = False          # we ticked Auto Complete and haven't unticked it yet
        self.have = {}                   # the last count of what the list needs: key -> [count, when, your level (for gold)]
        self.drops = {}                  # lower than before, seen once: key -> (count, how much was spent)
        self.used, self.born, self.audit_t, self.saved_t = 0.0, time.time(), 0.0, 0.0      # you were last in the game; this started; others last looked at
        self.starts = []                 # for each task: the value when it began (None = not begun)
        self.worked = False              # something was farmed since the top of the list
        self.nagged = False              # you've been told it can't do its part
        self.game = None
        self.tally = contracts.Tally(self.log, os.path.join(os.path.dirname(self.path), "contract_bombs.csv"))
        self.fresh()
        self.load()

    sub = None             # the task that's farmed meanwhile, while the current one's star is on a locked floor
    no_sub = 0.0           # no such stand-in before then (the last one didn't work)

    @property
    def start(self):
        """The value when the task being farmed began."""
        i = self.at if self.sub is None else self.sub
        return self.starts[i] if i < len(self.starts) else None

    @start.setter
    def start(self, value):
        i = self.at if self.sub is None else self.sub
        if i < len(self.starts):
            self.starts[i] = value

    waiting = False        # you're in the game: it acts again once you leave it

    def fresh(self):
        """Forget what was confirmed: set up and check again, soon."""
        self.ready, self.next, self.fails, self.why = False, 0.0, 0, ""
        self.sub, self.no_sub = None, 0.0
        self.forget()
        self.setup_t = None
        self.blocked = None                          # (why, waits for a menu to go): the list can't go on
        self.contract = None                         # (number, floor) of the one being farmed
        self.again_in = CONTRACT_AGAIN
        self.stayed, self.clear = False, 0.0         # was it open a moment ago; when could it last be read?
        self.watch, self.stay = 0.0, False           # after a bombing: until when Contracts stays open; is it open now?
        self.tally.forget()

    def forget(self):
        """Another task gets farmed: its own numbers, floor and bombing."""
        self.value = self.moved_t = self.rate_from = self.seen = self.where = None
        self.counts, self.rate, self.told_eta = [], None, False      # (when, value) of the last checks, for the time left
        self.armed = False                           # rainbow bombing may go: autobomb off, drones pause on G.Rainbow

    def stand_in(self, i):
        """Farm task `i` meanwhile; None = back to the current task."""
        if i != self.sub:
            self.sub = i
            self.forget()

    # ---------------------------------------------------------------- saved list
    KEEP = ("on", "repeat", "tasks", "marks", "at", "finished", "owe_untick", "starts", "worked", "have")

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        tasks = [t for t in d.get("tasks", []) if isinstance(t, dict) and not problem(t)]
        same = len(tasks) == len(d.get("tasks", []))
        for k in self.KEEP:
            if k in d:
                setattr(self, k, d[k])
        self.tasks = tasks
        if not isinstance(self.have, dict):
            self.have = {}
        if not same or len(self.marks) != len(tasks) or not 0 <= self.at < max(1, len(tasks)):
            self.marks, self.at, self.starts, self.finished = [""] * len(tasks), 0, [None] * len(tasks), False
        if len(self.starts) != len(tasks):                           # saved before December 24, 7 PM: only the current task's
            self.starts = [None] * len(tasks)
            self.start = d.get("start")

    def save(self):
        if not tracker.WRITE:
            return
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({k: getattr(self, k) for k in self.KEEP}, f, indent=1)
        os.replace(tmp, self.path)

    # ---------------------------------------------------------------- what the app calls
    def order(self, name, *args):
        """From the window: have the helper's thread call switch / set_tasks / set_repeat / skip / rewind."""
        self.orders.put((name, args))

    def do_orders(self):
        while not self.orders.empty():
            name, args = self.orders.get()
            getattr(self, name)(*args)

    def call(self, job):
        """For the phone: job(this list), between two rounds."""
        job(self)

    def set_repeat(self, on):
        self.repeat = bool(on)
        self.save()

    def set_tasks(self, tasks):
        """A changed list. The task being farmed carries on if it's still there; if it was removed or
        changed, the one now in its place starts. New tasks after a finished list get farmed too."""
        now, at, sub = self.task(), self.at, self.doing()
        began = {id(t): s for t, s in zip(self.tasks, self.starts)}
        old = {id(t): m for t, m in zip(self.tasks, self.marks)}
        self.tasks = list(tasks)
        self.marks = [old.get(id(t), "") for t in tasks]
        self.starts = [began.get(id(t)) for t in tasks]
        for t in tasks:
            if id(t) not in old:                          # a goal you just typed already allows for what you've spent
                self.have.pop(self.key(t), None)
                self.drops.pop(self.key(t), None)
        self.audit_t = 0.0
        kept = [i for i, t in enumerate(tasks) if t is now]
        if kept:
            self.at = kept[0]
            if self.finished and self.at + 1 < len(tasks):
                self.at, self.finished = self.at + 1, False
                self.fresh()
            elif self.sub is not None:                    # a stand-in is still one only below the current task
                there = [i for i, t in enumerate(tasks) if t is sub and i > self.at]
                if there:
                    self.sub = there[0]
                else:
                    self.stand_in(None)
                self.ready, self.next = False, 0.0        # the order may have changed: choose again
        else:
            self.at, self.finished = (at if at < len(tasks) else 0), False
            self.fresh()
        if not self.finished:                             # everything from the current task on is still to come: also what
            self.marks[self.at:] = [""] * len(self.marks[self.at:])      # was skipped or done and has been moved below it
        if not tasks:
            self.on = False
        self.save()

    def rewind(self):
        self.at, self.marks, self.finished = 0, [""] * len(self.tasks), False
        self.starts, self.worked = [None] * len(self.tasks), False
        self.fresh()
        self.save()

    def switch(self, on):
        self.on = bool(on) and bool(self.tasks)
        if self.on and self.finished:
            self.rewind()
        self.fresh()
        self.save()

    def skip(self):
        if self.on and self.task() and not self.finished:
            self.log(f"Farming: skipped \"{title(self.task())}\".")
            self.leave("skipped")

    def back_off(self):
        """You used the game: confirm floor, bombing and Auto Complete again before farming on."""
        self.armed = self.stay = False
        self.tally.doubt()
        if self.ready:
            self.ready, self.next = False, 0.0

    def task(self):
        return self.tasks[self.at] if self.tasks and self.at < len(self.tasks) else None

    def doing(self):
        """The task being farmed: the current one, or its stand-in."""
        return self.task() if self.sub is None else self.tasks[self.sub]

    def bombing(self):
        """The bombing of the task being farmed, or None when the list isn't running (the floor bomber is yours then)."""
        t = self.doing() if self.on else None
        return t.get("bombing", "none") if t else None

    def busy(self, now):
        """Is there something to do right now?"""
        return bool((self.on and self.tasks and now >= self.next) or (self.owe_untick and not self.contracting() and now >= self.next))

    def contracting(self):
        t = self.task()
        return bool(self.on and t and t["kind"] == "contracts" and not self.finished)

    def bombed(self, now, follow_up=False):
        """A rainbow floor was just bombed. Farming contracts: look at the contract now, not at the next regular check."""
        if self.contracting():
            self.tally.bombed(follow_up)
            if self.ready:
                self.watch, self.next = now + CONTRACT_WATCH, now

    # ---------------------------------------------------------------- one step
    def step(self, now, game):
        """Do what's due. -> True if the game was used (not for a mere glance at the open Contracts menu)."""
        if not self.busy(now):
            return False
        self.game, self.now, self.stayed, self.stay = game, now, self.stay, False
        if self.owe_untick and not self.contracting():          # whatever ended the Contracts task
            if not self.untick(game):
                self.again(now, "couldn't untick Contracts' Auto Complete box")
        elif not self.ready:
            self.set_up(now, game)
        else:
            did = self.check(now, game)
            if self.stay:                # Contracts stays open for the rest of the bars
                return did
            if self.ready and not self.fails and not self.finished:
                self.audit(now, game)
                if now - self.saved_t >= 60 or now < self.saved_t:       # so a restart knows the last counts too
                    self.saved_t = now
                    try:
                        self.save()
                    except OSError:
                        pass             # the next minute, then
                if self.drops:           # seen once: make sure right away
                    self.next = min(self.next, now + 1.0)
        game.home()                      # not reached when you took over (navigate.Stop): the game is yours then
        return True

    def untick(self, game):
        if game.set_auto_complete(False):
            self.owe_untick = False
            self.fails = 0
            self.log("Farming: Contracts' Auto Complete is unticked.")
            self.save()
            return True
        return False

    def again(self, now, why):
        """Something didn't work or couldn't be read: try again shortly; after TRIES, give up on the task."""
        lost = getattr(self.game, "unknown", False)
        if lost:                                                     # no task's fault, and the next one would fail too:
            why = "the game shows a menu or popup I don't know"       # stay on this one until it's gone (Dec 23: a menu left
        self.fails, self.why = self.fails + 1, why                   # open and scrolled down cost the whole list)
        self.next = now + RETRY
        if self.fails < TRIES:
            return True
        if lost:
            self.next, self.blocked = now + RETRY_LOST, (why, True)
            if not self.nagged:
                self.nagged = True
                self.notify(f"Farming is waiting: {why}. It carries on by itself once that's closed.")
            return True
        self.fails = 0
        if self.sub is not None:                                     # only the stand-in's trouble: the current task goes on waiting
            self.log(f"Farming: couldn't farm \"{title(self.doing())}\" meanwhile: {why}.")
            self.stand_in(None)
            self.no_sub, self.ready = (now // 1800 + 1) * 1800, False      # the next time the stars move
            return True
        if not self.on or self.finished or not self.task() or (self.owe_untick and not self.contracting()):
            self.next = now + 900                                    # nothing to skip: ask for help once, keep trying
            self.blocked = (why, False) if self.on else None
            if not self.nagged:
                self.nagged = True
                self.notify(f"Farming: {why}. Please take a look.")
            return True
        self.notify(f"Farming: stuck on \"{title(self.task())}\": {why}. Moving on.")
        self.leave("stuck")
        return True

    def set_up(self, now, game):
        """Auto Complete, floor and bombing as this task wants them - each only touched if it isn't already."""
        go = None
        if self.task()["kind"] == "star":
            go = self.find_star(now, game)
            if go is None:
                return self.again(now, "couldn't read the floor list")
        t = self.doing()
        pause = SPECIAL.get(t.get("item"), {}).get("paused", False)
        for what in () if pause else readers.PAUSES:
            if not game.set_paused(what, False):
                return self.again(now, f"couldn't set the {what} going")
        if t.get("bombing") == "rainbow" and not self.armed:         # first, so nothing else can hold the bombing up
            if pause and not game.set_paused("drones", False):       # its label would cover the other drone button's
                return self.again(now, "couldn't set the drones going")
            if not game.set_autobomb(None):
                return self.again(now, "couldn't stop the autobomb")
            if not game.set_drones("g_rainbow"):
                return self.again(now, "couldn't set the drones to pause on G.Rainbow floors")
            self.armed = True
        c = None
        if t["kind"] == "contracts" and not self.finished:
            c = game.contract()
            if c is None:
                return self.again(now, "couldn't read the Contracts menu")
            self.tally.seen(c["number"], now, c["floor"], c.get("need"))
            value = c["points" if t.get("count") not in ("done", "number") else "number"]
            if value is None:
                return self.again(now, "couldn't read the contract points")
            if self.begin(t, value, now):
                return True                                          # already there: never tick the box
            if not c["auto"]:
                self.owe_untick = True                               # noted first, so a crash can't leave it ticked
                self.save()
                if not game.set_auto_complete(True):
                    return self.again(now, "couldn't tick Contracts' Auto Complete box")
            self.owe_untick = True
            go = c["floor"] or (self.contract[1] if self.contract and self.contract[0] == c["number"] else None)
            if go is None:
                return self.again(now, "couldn't read which floor the contract needs")
        elif t["kind"] != "star":
            go = None if t["kind"] == "contracts" else t.get("floor") or SPECIAL.get(t.get("item"), {}).get("floor")
            has_it = readers.FLOORS.get(t.get("item"))
            if go is None and has_it:
                now_on = game.floor()
                if now_on is None:
                    return self.again(now, "couldn't read the floor list")
                go = now_on if now_on in has_it else has_it[-1]
        if go and game.floor(go) != go:
            return self.again(now, f"couldn't get to floor {go}")
        if c:
            self.contract = (c["number"], go)
        if t.get("bombing") != "rainbow":
            want = t["bomb"] if t.get("bombing") == "auto" else None
            if not game.set_drones("off"):                           # before autobombing starts, after it stops
                return self.again(now, "couldn't set the drones to never pause")
        for what in readers.PAUSES if pause else ():                 # before any autobombing starts
            if not game.set_paused(what, True):
                return self.again(now, f"couldn't pause the {what}")
        if t.get("bombing") != "rainbow":
            if not game.set_autobomb(want):
                return self.again(now, f"couldn't autobomb with the {readers.BOMB_NAMES[want]} and cherries saved" if want
                                  else "couldn't stop the autobomb")
        if go and go != self.where:
            self.log(f"Farming: \"{title(t)}\" on floor {go}.")
        self.where = go or self.where
        self.ready, self.setup_t, self.fails, self.next, self.nagged, self.blocked = True, now, 0, now, False, None
        self.save()
        return True

    def find_star(self, now, game):
        """The floor for the current task's star. On none that's in the list (each star is always somewhere: then it's on
        a locked floor), the next star task that is on one stands in until the stars move. -> 0: none. None: unreadable."""
        want = self.task()["item"]
        go = game.star_floor(want)
        if go is None:
            return None
        if go:
            if self.sub is not None:
                self.log(f"Farming: {want} can be reached again.")
            self.stand_in(None)
            return go
        others = [] if self.finished or now < self.no_sub else [
            i for i, t in enumerate(self.tasks) if i > self.at and t["kind"] == "star" and t["item"] != want]
        on = game.stars_now() if others else {}
        if on is None:
            return None
        if want in on:                                               # the stars moved between the two looks
            self.stand_in(None)
            return on[want]
        i = next((i for i in others if self.tasks[i]["item"] in on), None)
        if i != self.sub or self.where is None:
            self.log(f"Farming: {want} is probably on a locked floor right now - " + (
                "waiting for the stars to move." if i is None else f"farming {self.tasks[i]['item']} until the stars move."))
        self.stand_in(i)
        if i is None:
            self.where = 0
            return 0
        return on[self.tasks[i]["item"]]

    def begin(self, t, value, now):
        """The first good reading of a task sets its starting point. -> True if the goal is already reached."""
        self.spent(t, value, now)
        if self.start is None:
            self.start = value
            self.save()
        if self.left(t, value) <= 0:
            self.reached(t, value)
            return True
        return False

    # ---------------------------------------------------------------- what you spend
    @staticmethod
    def key(t):
        """What a task counts, if that can be spent, else None."""
        if t["kind"] == "level" or (t["kind"] == "contracts" and t.get("count") in ("done", "number")):
            return None
        return f"{t['kind']}/{t.get('item') or ''}"

    def watched(self):
        """The tasks whose goal goes down when you spend: the current one and what's still to come -> {key: [index, ...]}"""
        out = {}
        for i, t in enumerate(self.tasks):
            if i >= self.at and not self.finished and self.key(t) and (t.get("count") != "more" or self.starts[i] is not None):
                out.setdefault(self.key(t), []).append(i)
        return out

    def spent(self, t, value, now):
        """A fresh count. Lower than the last one, and you were in the game in between: you spent some. It has to be seen
        twice, and what was farmed meanwhile is counted in."""
        key = self.key(t)
        if key is None or self.finished:
            return
        had, level = self.have.get(key), self.game.top_bar("level") if t["kind"] == "gold" else None
        prestige = bool(had and level and had[2] and level < had[2])                       # your gold is gone, but not spent
        if not had or value >= had[0] or prestige or max(self.used, self.born) <= had[1]:
            self.drops.pop(key, None)
            self.have[key] = [value, now, level]
            return
        first = self.drops.get(key)
        if first is None or value < first[0]:
            farmed = (self.rate or 0) * min(SPENT_GAP, now - had[1]) if t is self.doing() else 0
            self.drops[key] = (value, int(round(had[0] - value + farmed)))
            return
        del self.drops[key]
        self.have[key] = [value, now, level]
        self.lower(key, first[1])

    def lower(self, key, n):
        """You spent n: that much comes off the goals for it (and off where those tasks started: the progress stays)."""
        t = None
        for i in self.watched().get(key, ()):
            t = self.tasks[i]
            if t.get("count") != "more":
                t["goal"] = max(1, t["goal"] - n)                    # (the same dict: the window has it too)
            if self.starts[i] is not None:
                self.starts[i] -= n
            what = {"star": f"{t['item']} stars", "vein": t["item"], "gold": "gold", "contracts": "contract points"}.get(
                t["kind"], f"{t['item']} {t['kind']}s")
            self.log(f"Farming: you spent about {short(n)} {what}. " + (
                f"They still count for \"{title(t)}\"." if t.get("count") == "more" else f"New goal: \"{title(t)}\"."))
        if t:
            self.save()

    def audit(self, now, game):
        """Look at what the tasks still to come need, too: after you were in the game, and every 15 minutes."""
        all_, mine = self.watched(), self.key(self.doing())
        for d in (self.have, self.drops):
            for k in [k for k in d if k not in all_ and k != mine]:
                del d[k]
        rest = [self.tasks[ii[0]] for k, ii in all_.items() if k != mine and not k.startswith("contracts")]
        if not rest or not (self.used > self.audit_t or now >= self.audit_t + SETUP_EVERY or any(self.key(t) in self.drops for t in rest)):
            return
        self.audit_t = now
        for t in sorted(rest, key=lambda t: t["kind"] not in CHEAP):
            if t["kind"] in CHEAP:
                game.home()
            value = self.measure(t, game)[0]
            if value is None:
                self.audit_t = now - SETUP_EVERY + RETRY_LOST        # (its last count is kept: nothing is missed)
            else:
                self.spent(t, value, now)

    def left(self, t, value):
        base = self.start if t.get("count") in ("more", "done") else 0
        return t["goal"] - (value - (base or 0))

    def measure(self, t, game):
        """-> (the goal's value, contract details or None); value None = unreadable."""
        k = t["kind"]
        if k in CHEAP:
            return game.top_bar(k), None
        if k == "contracts":
            c = game.contract(self.contract and self.contract[0], self.stayed and self.now - self.clear < 2)
            return (None if c is None else c["number" if t.get("count") in ("done", "number") else "points"]), c
        if k in ("vein", "star"):
            return game.resource("bag" if k == "vein" else "star", t["item"]), None
        return game.resource("w1" if t["item"] in readers.ORES[1] else "w2", t["item"], k), None

    @staticmethod
    def rotation(now):
        """The stars change floors at :00 and :30 -> the next time to look where they are. Several looks, as the floor
        list can lag behind (Dec 24, 7 PM: still the old floors 5 s past; seen too late, 15 minutes later, 4 times that day)."""
        half = now // 1800 * 1800
        return next(half + s for s in STAR_LOOKS if half + s > now)

    def check(self, now, game):
        t = self.doing()
        if self.finished:                                            # end of the list: keep its last farming going
            self.ready, self.next = False, now + SETUP_EVERY         # (still armed: the bombing goes on meanwhile)
            if t["kind"] == "star":
                self.next = min(self.next, self.rotation(now))
            return True
        value, c = self.measure(t, game)
        if c:
            self.tally.seen(c["number"], now, c["floor"], c.get("need"))
            if c["floor"]:
                self.clear = now
            elif c.get("glance"):                                    # dimmed for a moment: look again next tick
                self.stay, self.next = True, now
                return False
        if value is None:
            return self.again(now, "couldn't read how much there is")
        self.fails, self.nagged, self.blocked = 0, False, None
        if self.begin(t, value, now):
            return True
        if self.key(t) in self.drops:                                # lower than before: nothing goes by it until it's seen again
            self.next = now + 1.0
            return True
        self.worked = True
        seen = (value, c and c["number"])
        if self.moved_t is None or seen != self.seen:
            self.moved_t, self.seen = now, seen
        limit = None if t["kind"] in CHEAP else IDLE_LIMIT.get(t["kind"], IDLE_ELSE)
        if limit and now - self.moved_t > limit and self.sub is not None:
            self.moved_t = now                                       # it's only a stand-in: never a reason to move on
        if limit and now - self.moved_t > limit:
            self.notify(f"Farming: \"{title(t)}\" hasn't moved for {limit / 3600:.0f} hours. Moving on.")
            self.leave("stuck")
            return True
        same = bool(c and c["auto"] and self.contract and c["number"] == self.contract[0])
        if same and c.get("full"):                                   # enough bars, but they're only taken when the menu opens
            self.next, self.again_in = now + self.again_in, min(2 * self.again_in, CONTRACT_EVERY)
            return True
        self.again_in = CONTRACT_AGAIN
        if same and now < self.watch:
            self.stay, self.next = True, now                         # bars are still coming in: look again next tick
            return not c.get("glance")
        self.value = value
        self.keep_count(t, value, now)
        self.next = now + self.wait(t, value, now)
        # Dylan's rule: with Auto Complete ticked, the same number means this contract isn't finished yet - stay
        if c and c["auto"] and self.contract and c["number"] != self.contract[0] and c["floor"]:
            go = c["floor"]                                          # the next contract: its red up-arrow
            if go != self.where and not game.follow(c["number"], go):
                self.ready, self.next = False, now
                return True
            self.contract, self.watch = (c["number"], go), 0.0
            if go != self.where:
                self.log(f"Farming: \"{title(t)}\" on floor {go}.")
            self.where = go
        elif c and (not c["auto"] or self.contract is None or c["number"] != self.contract[0]):
            self.ready, self.next = False, now
        elif now - self.setup_t >= SETUP_EVERY or (t["kind"] == "star" and self.rotation(self.setup_t) <= now):
            self.ready, self.next = False, now
        elif t["kind"] == "star":
            self.next = min(self.next, self.rotation(now))
        return True

    def keep_count(self, t, value, now):
        """The pace over the last 10 minutes: the newest count minus the oldest, divided by the time between.
        One small sum per check (every 15 to 60 s); there's nothing to add up."""
        c = self.counts
        if c and value < c[-1][1]:                                   # some was spent: count anew
            c.clear()
        c.append((now, value))
        while len(c) > 2 and c[1][0] <= now - (PACE_SLOW if t["kind"] in ("star", "contracts", "level") else PACE):
            c.pop(0)
        took, got = now - c[0][0], value - c[0][1]
        self.rate = got / took if took >= PACE_MIN and got > 0 else None
        if self.rate and took >= PACE and not self.told_eta:         # one line in the log, once it's settled
            self.told_eta = True
            self.log(f"Farming: {self.estimate(now)}.")

    def estimate(self, now=None):
        """The time left and when that is, in one line; "" when there's nothing to estimate."""
        t, v, rate, c = self.doing(), self.value, self.rate, self.counts
        if not self.on or not t or self.finished or v is None or not c:
            return ""
        if not rate:
            return "Time left: still measuring the pace"
        end = c[-1][0] + max(0, self.left(t, v)) / rate
        left = end - (time.time() if now is None else now)
        if left > 366 * 86400:
            return f"{pace(rate)}: more than a year to go"
        when = time.strftime("%a %b %d, %I:%M %p", time.localtime(end)).replace(" 0", " ").replace(", 0", ", ")
        return f"{pace(rate)}: about {span(left)} left, done around {when}" if left > 0 else f"{pace(rate)}: done any moment now"

    def wait(self, t, value, now):
        """How long until the next look: half the time that's left at the rate seen so far."""
        if t["kind"] in CHEAP:
            return FAST
        if t["kind"] == "contracts":
            return CONTRACT_EVERY
        lo, hi = GAP_ELSE
        a = self.rate_from
        if a is None or value < a[1]:
            self.rate_from = (now, value)
            return lo
        rate = (value - a[1]) / max(1.0, now - a[0])
        if rate <= 0:                            # nothing yet: soon again, then less and less often
            return min(hi, max(lo, now - a[0]))
        return min(hi, max(lo, 0.5 * self.left(t, value) / rate))

    def reached(self, t, value):
        self.log(f"Farming: done - \"{title(t)}\" (now {short(value)}).")
        if self.sub is not None:                                     # a stand-in: it goes above the current task, with what's over
            i, at = self.sub, self.at
            self.stand_in(None)
            for name, new in (("tasks", t), ("marks", "done"), ("starts", None)):
                row = list(getattr(self, name))
                del row[i]
                row.insert(at, new)
                setattr(self, name, row)
            self.at, self.worked, self.ready, self.next = at + 1, True, False, 0.0
            self.save()
            self.on_done(title(t), f"Next: {title(self.task())}")
            return
        self.leave("done")
        self.on_done(title(t), "That was the last one: the list is finished. The last task keeps going." if self.finished
                     else f"Next: {title(self.task())}")

    def leave(self, mark):
        """On to the next task (or the end of the list)."""
        self.stand_in(None)
        self.marks[self.at] = mark
        self.start = None
        self.fresh()
        if self.at + 1 < len(self.tasks):
            self.at += 1
            self.log(f"Farming: next, \"{title(self.task())}\".")
        elif self.repeat and self.worked:
            self.at, self.marks, self.worked = 0, [""] * len(self.tasks), False
            self.log("Farming: list finished - starting again from the top.")
        else:
            self.finished, self.have, self.drops = True, {}, {}
            why = " (every goal was already reached, so repeating it would do nothing)" if self.repeat else ""
            self.notify(f"Farming list finished{why}. Keeping the last task going.")
        self.save()

    def summary(self):
        """The list as plain data, for the phone. Only on the helper's own thread."""
        out = []
        for i, (t, m) in enumerate(zip(self.tasks, self.marks)):
            d = {"title": title(t), "mark": m, "task": dict(t), "now": self.on and i == self.at}
            if self.on and i == self.sub:
                d["meanwhile"] = True
            if self.on and t is self.doing() and self.value is not None and not self.finished:
                d["value"], d["left"] = short(self.value), short(max(0, self.left(t, self.value)))
                if self.start is not None:                           # how far it is since the task began
                    todo = t["goal"] if t.get("count") in ("more", "done") else t["goal"] - self.start
                    d["part"] = round(min(1.0, max(0.0, (self.value - self.start) / todo)), 4) if todo > 0 else 1.0
            out.append(d)
        return {"on": self.on, "repeat": self.repeat, "finished": self.finished, "at": self.at, "status": self.status(),
                "eta": self.estimate(), "tasks": out}

    def status(self):
        """One line for the window."""
        t = self.task()
        if not self.on or not t:
            return "Off"
        if self.finished:
            return "List finished - keeping the last task going"
        if self.waiting and not self.ready:
            return f"Task {self.at + 1} of {len(self.tasks)}: waits until you leave the game"
        if self.fails:
            return f"Task {self.at + 1} of {len(self.tasks)}: {self.why} - trying again"
        if self.sub is not None:
            s = self.doing()
            return (f"Task {self.at + 1} of {len(self.tasks)}: {t['item']} can't be reached. Meanwhile {s['item']}"
                    + ("" if self.value is None else f": {short(self.value)} now, {short(max(0, self.left(s, self.value)))} to go"))
        if self.value is None:
            return f"Task {self.at + 1} of {len(self.tasks)}: getting set up"
        left = self.left(t, self.value)
        return f"Task {self.at + 1} of {len(self.tasks)}: {short(self.value)} now, {short(max(0, left))} to go"
