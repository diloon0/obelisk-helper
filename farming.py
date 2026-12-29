"""The farming task list: farm, check, and either keep farming or go on to the next task.

A task is a small dict:
  kind     level | gold | ore | bar | vein | star | contracts | climb
  item     the ore, bar, vein or star (not for level, gold and contracts)
  floor    where to farm; None = it finds the floor itself: an ore, bar or vein's own floors (it stays put if
           the mine is already on one, else goes to the deepest), a star's, a contract's. Level and gold: stays
  bombing  none | auto | rainbow       (one choice: autobombing and rainbow bombing never run together)
  bomb     which bomb to autobomb with (a key of readers.BOMB_NAMES)
  goal     the number to reach (climb: the floor to get to)
  count    total = have this many in all; more = this many more than when the task started
           (contracts: done = this many more contracts completed; number = reaching this contract's number;
           points = contract points in all)

While a task bombs rainbow floors, the drones are set to pause on G.Rainbow floors; in every other task
they never pause (nothing would bomb the floor they'd be waiting on). Drones and chain bombs can also be paused
altogether: that's for the veins in SPECIAL only, and every other task sets both going again.

Climbing: the Auto button under the floor arrows is switched on, and the game does the rest: the mine goes down by itself,
floor by floor. All the helper does is look in the floor list which floor it's on, until that's the goal floor. (It never
travels: that would switch Auto off.) Auto is switched off again before anything else is farmed, and wherever a task needs
the mine to stay on a floor.

A task that can't be reached waits: its floor is locked (after a prestige), or its star is on a locked floor. The next
task below it that can be reached is farmed meanwhile (never Contracts); with none, another star is collected.

The list: tasks[:at] are over (done or stuck), tasks[at] is the current one, and what's below it is still to come. You can put
any task anywhere in what's to come, or make it the current one (place, make_current); the one that was current goes on later
where it left off, with its progress, its pace and the time it was farmed (ROW).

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
         "contracts": "Contracts", "climb": "Climb to floor"}
OWN_FLOOR = ("star", "contracts", "climb")           # these find their floor themselves, always
BOMBING = {"none": "No bombing", "auto": "Autobomb", "rainbow": "Rainbow floors"}
UNIT = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}
CHEAP = ("level", "gold")            # read from the mining screen, nothing to open

STAR_LOOKS = (5, 12, 25, 60, 150, 1805)      # s past :00 and :30 to look at the stars' floors
CLIMB_EVERY = 30.0                   # s between looks at which floor the mine is on while climbing
FAST, SETUP_EVERY = 15.0, 900.0      # s between looks at level/gold; between checks that the setup still holds
CONTRACT_EVERY = 30.0                # s between looks at Contracts in a task that doesn't bomb rainbow floors
CONTRACT_AGAIN = 0.5                 # s that Contracts is closed when its bar is full but wasn't taken, before one more look
GAP_ELSE = (15.0, 60.0)              # the same for goals read in Resources (open for about 0.3 s each time)
RETRY_LOST = 60.0                    # the same while the game shows something unknown: for as long as it takes
RETRY, TRIES = 20.0, 6               # a step that didn't work or couldn't be read: again after 20 s, 6 times
IDLE_LIMIT = {"star": 6 * 3600.0, "contracts": 12 * 3600.0, "climb": 12 * 3600.0}    # no change at all for this long = stuck (never for level and gold)
IDLE_ELSE = 3 * 3600.0
PACE, PACE_SLOW = 600.0, 3600.0      # the time left is worked out from the last 10 min; 1 h for what comes one at a time
SPENT_GAP = 900.0                    # s of farming at the usual pace that are counted in when working out what you spent
PACE_MIN = 120.0                     # s of counting before there's a first estimate
# What's kept for each task, a list for each, as long as the list of tasks: its name -> what a new task has.
# marks "" | done | stuck | skipped; starts: the value when it began (None = not begun); got: for a "more" task, how much it had
# when it was left; ids: a number that stays the same wherever the task goes; paces: [its last rate per second, when that was];
# spans: s it was farmed so far; last: its last count (`have` is newer, for what can be spent)
ROW = {"marks": "", "starts": None, "got": 0, "ids": None, "paces": None, "spans": 0.0, "last": None}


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
    if t["kind"] == "climb" and not (isinstance(t["goal"], int) and t["goal"] <= readers.LAST[2]):
        return f"the floor to climb to must be 1 to {readers.LAST[2]}"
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
    elif k == "climb":
        s = f"{KINDS[k]} {g}"
    elif k in CHEAP:
        s = f"{KINDS[k]}: " + (f"{g} more" if t.get("count") == "more" else f"reach {g}")
    else:
        s = f"{t['item']} {KINDS[k].lower() + 's' if k != 'vein' else ''}".rstrip() + ": " + (
            f"{g} more" if t.get("count") == "more" else f"reach {g}")
    if k not in OWN_FLOOR:
        s += f", floor {t['floor']}" if t.get("floor") else "" if t.get("item") in readers.FLOORS else ", current floor"
    b = t.get("bombing", "none")
    return s + ("" if b == "none" else ", rainbow bombing" if b == "rainbow" else f", autobomb {readers.BOMB_NAMES[t['bomb']]}")


class Farm:
    """The list, where it is, and what to do next. step() does at most one errand (under ~1 s)."""

    def __init__(self, log=print, notify=lambda text: None, path=None):
        self.log, self.notify, self.path = log, notify, path or FILE
        self.on_done = lambda title, then: None      # a task was completed (for the phone)
        self.on_count = lambda t, value: None        # what a task counts was read (for the to-do list)
        self.orders = queue.SimpleQueue()    # what you clicked in the window, done by the helper's own thread
        self.on, self.repeat, self.tasks, self.skip_to = False, False, [], "next"        # (a skipped task goes: next | bottom)
        self.last_id = 0
        for k in ROW:
            setattr(self, k, [])
        self.at, self.finished = 0, False
        self.climbing = False            # we switched the floors' Auto button on, and not off again yet
        self.owe_untick = False          # we ticked Auto Complete and haven't unticked it yet
        self.have = {}                   # the last count of what the list needs: key -> [count, when, your level (for gold)]
        self.drops = {}                  # lower than before, seen once: key -> (count, how much was spent)
        self.used, self.born, self.audit_t, self.saved_t = 0.0, time.time(), 0.0, 0.0      # you were last in the game; this started; others last looked at
        self.worked = False              # something was farmed since the top of the list
        self.nagged = False              # you've been told it can't do its part
        self.game = None
        self.tally = contracts.Tally(self.log, os.path.join(os.path.dirname(self.path), "contract_bombs.csv"))
        self.fresh()
        self.load()

    out = ""               # why the current task can't be reached right now ("floor 56 is locked"); "" = it can
    sub = None             # the task that's farmed meanwhile
    star = None            # or, with no such task, just any star that's collected meanwhile
    shut = None            # the current task's floors, when they turned out to be locked
    shut_t = 0.0
    no_sub = 0.0           # no such stand-in before then (the last one didn't work)

    def mine(self):
        """Where the task being farmed is in the list; None = it isn't in it (just any star)."""
        i = self.at if self.sub is None else self.sub
        return i if not self.star and i < len(self.tasks) else None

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
        self.sub, self.star, self.out, self.shut, self.no_sub = None, None, "", None, 0.0
        self.forget()
        self.setup_t = None
        self.blocked = None                          # (why, waits for a menu to go): the list can't go on
        self.contract = None                         # (number, floor) of the one being farmed
        self.reopened = False                        # its bar was full, so this is the second look
        self.look = False                            # a rainbow floor was bombed: look at Contracts before any chore (stars go first)
        self.tally.forget()

    def forget(self):
        """Another task gets farmed: its own numbers, floor and bombing."""
        self.value = self.moved_t = self.rate_from = self.seen = self.where = None
        self.counts, self.rate, self.told_eta = [], None, False      # (when, value) of the last checks, for the time left
        self.brought = None                          # the pace it had when these checks began
        self.armed = False                           # rainbow bombing may go: autobomb off, drones pause on G.Rainbow

    def stand_in(self, i, star=None, out=""):
        """Farm task `i`, or collect `star`, meanwhile; neither and no `out` = back to the current task."""
        if (i, star, out) != (self.sub, self.star, self.out):
            self.sub, self.star, self.out = i, star, out
            self.forget()

    # ---------------------------------------------------------------- saved list
    KEEP = ("on", "repeat", "tasks", "at", "finished", "owe_untick", "climbing", "worked", "have", "skip_to", "last_id", *ROW)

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
            self.at, self.finished = 0, False
            for k in ROW:
                setattr(self, k, [])
        old = len(self.starts) != len(tasks)                         # saved before December 24, 7 PM: only the current task's
        for k, none in ROW.items():                                  # (a list that wasn't kept yet when this was saved)
            if len(getattr(self, k)) != len(tasks):
                setattr(self, k, [none] * len(tasks))
        if old and same:
            self.start = d.get("start")
        if self.skip_to not in ("next", "bottom"):
            self.skip_to = "next"
        self.name_them()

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

    def name_them(self):
        """Every task gets its id."""
        self.last_id = max([self.last_id] + [i for i in self.ids if i])
        for n, i in enumerate(self.ids):
            if not i or i in self.ids[:n]:
                self.last_id += 1
                self.ids[n] = self.last_id

    def set_skip_to(self, where):
        self.skip_to = "bottom" if where == "bottom" else "next"
        self.save()

    def find(self, i):
        """Where the task with this id is, or None."""
        return self.ids.index(i) if i in self.ids else None

    def park(self):
        """The current task is left for now: what it has so far is noted, so it can go on from there."""
        t = self.task()
        if not t or self.finished:
            return
        if t.get("count") in ("more", "done") and self.starts[self.at] is not None:
            had = (self.have.get(self.key(t)) or [None if self.out else self.value])[0]
            had = self.last[self.at] if had is None else had
            if had is not None:                                      # (never counted yet: it goes on from the same start)
                self.got[self.at] = max(0, had - self.starts[self.at])      # what you spend until it's back doesn't matter
                self.starts[self.at] = None

    def renew(self, i):
        """Task i is over, or starts over: nothing of it is there yet (what it cost in time and its pace stay)."""
        self.starts[i], self.got[i], self.last[i] = None, 0, None

    def arrange(self, over, queue):
        """The whole list anew, as numbers into the old one: what's over, and what's to come (its first is the current task)."""
        changed = self.finished or not queue or queue[0] != self.at
        if changed:
            self.park()
        for i in queue:
            if self.marks[i] == "done":                              # farmed once more
                self.renew(i)
                self.spans[i] = 0.0
            self.marks[i] = ""
        order, sub = over + queue, self.sub
        for k in ("tasks", *ROW):
            row = getattr(self, k)
            setattr(self, k, [row[i] for i in order])
        self.audit_t = 0.0
        self.at = len(over) if queue else max(0, len(over) - 1)
        if not queue:                                                # nothing left to farm
            self.on, self.finished = False, bool(over)
        elif changed:
            self.finished = False
        if changed:
            self.fresh()
        else:
            if self.out or sub is not None:
                self.ready, self.next = False, 0.0                   # the order has changed: choose the stand-in again
            if sub is not None:                                      # a stand-in is still one only below the current task
                if sub in queue:
                    self.sub = order.index(sub)
                else:
                    self.stand_in(None)
        self.save()
        return changed

    def parts(self, but=None):
        """-> (what's over, what's to come), as numbers, without task `but`."""
        n = self.at + self.finished
        return [i for i in range(n) if i != but], [i for i in range(n, len(self.tasks)) if i != but]

    def place(self, i, before=None):
        """Put task i above task `before`, or at the bottom. Above the current task = it's the current one now.
        -> True if another task is the current one now."""
        over, queue = self.parts(i)
        queue.insert(len(queue) if before is None else queue.index(before), i)
        return self.arrange(over, queue)

    def make_current(self, i):
        """Farm task i now. The one that was current comes right after it."""
        over, queue = self.parts(i)
        return self.arrange(over, [i] + queue)

    def remove(self, i):
        return self.arrange(*self.parts(i))

    def set_repeat(self, on):
        self.repeat = bool(on)
        self.save()

    def set_tasks(self, tasks):
        """A changed list. The task being farmed carries on if it's still there; if it was removed or
        changed, the one now in its place starts. New tasks after a finished list get farmed too."""
        now, at, sub = self.task(), self.at, self.doing()
        old = {id(t): {k: getattr(self, k)[i] for k in ROW} for i, t in enumerate(self.tasks)}
        new, kept = [t for t in tasks if id(t) not in old], {id(t) for t in tasks}
        gone, same = [t for t in self.tasks if id(t) not in kept], None
        rows = dict(old)
        if len(new) == len(gone) == 1:                    # one was changed
            was = old[id(gone[0])]
            if all(new[0].get(k) == gone[0].get(k) for k in ("kind", "item", "goal", "count")):
                same = new[0]                             # only its floor or bombing: its progress stays
                rows[id(same)] = {**was, "marks": "", "paces": None}
            elif all(new[0].get(k) == gone[0].get(k) for k in ("kind", "item", "count", "floor", "bombing", "bomb")) and new[0].get("count") not in ("more", "done"):
                rows[id(new[0])] = {**was, "marks": ""}   # only the number to reach: its pace and time farmed stay
            else:
                rows[id(new[0])] = {**ROW, "ids": was["ids"]}
        self.tasks = list(tasks)
        for k, none in ROW.items():
            setattr(self, k, [rows.get(id(t), ROW)[k] for t in tasks])
        self.name_them()
        for t in tasks:
            if id(t) not in old and t is not same:                          # a goal you just typed already allows for what you've spent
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
            if self.out or sub is not now:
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
        self.at, self.finished = 0, False
        self.from_zero()
        self.fresh()
        self.save()

    def from_zero(self):
        """Every task starts over. (Its pace stays: that's still about right.)"""
        self.worked = False
        for k in ("marks", "starts", "got", "spans", "last"):
            setattr(self, k, [ROW[k]] * len(self.tasks))

    def switch(self, on):
        self.on = bool(on) and bool(self.tasks)
        if self.on and self.finished:
            self.rewind()
        self.fresh()
        self.save()

    def can_skip(self):
        """Is there another task to go on to?"""
        return bool(self.on and self.task() and not self.finished and (self.at + 1 < len(self.tasks) or self.at and self.repeat and self.worked))

    def skip(self):
        """On to the next task. This one goes on later where it left off: right after that one, or at the bottom (skip_to)."""
        if not self.can_skip():
            return False
        self.log(f"Farming: skipped \"{title(self.task())}\".")
        if self.at + 1 < len(self.tasks):
            over, (now, first, *rest) = self.parts()
            self.arrange(over, [first, *rest, now] if self.skip_to == "bottom" else [first, now, *rest])
            self.log(f"Farming: next, \"{title(self.task())}\".")
        else:
            self.leave("skipped")                                    # the last one: the list starts over from the top
        return True

    def back_off(self):
        """You used the game: confirm floor, bombing and Auto Complete again before farming on."""
        self.armed = False
        self.tally.doubt()
        if self.ready:
            self.ready, self.next = False, 0.0

    def task(self):
        return self.tasks[self.at] if self.tasks and self.at < len(self.tasks) else None

    def doing(self):
        """The task being farmed: the current one, or its stand-in."""
        if self.star:
            return {"kind": "star", "item": self.star, "goal": 1, "count": "more"}
        return self.task() if self.sub is None else self.tasks[self.sub]

    def until(self):
        return "until the stars move" if self.task()["kind"] == "star" else "until it opens"

    def meanwhile(self):
        """What's farmed instead of the current task, in a word or two; "" when nothing is."""
        t = self.doing()
        return (f"{self.star} stars" if self.star else "" if self.sub is None else f"the climb to floor {t['goal']}"
                if t["kind"] == "climb" else t.get("item") or KINDS[t["kind"]])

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
        """A rainbow floor was just bombed. Farming contracts: that's when to look whether this one is completed, once.
        (Dylan, Dec 28: the bars are there as soon as the last bomb is fired, the game has no delay.)"""
        if self.contracting():
            self.tally.bombed(follow_up)
            if self.ready:
                self.look, self.next = True, now

    # ---------------------------------------------------------------- one step
    def step(self, now, game):
        """Do what's due. -> True if the game was used."""
        if not self.busy(now):
            return False
        self.game, self.now, self.look = game, now, False
        if self.owe_untick and not self.contracting():          # whatever ended the Contracts task
            if not self.untick(game):
                self.again(now, "couldn't untick Contracts' Auto Complete box")
        elif not self.ready:
            self.set_up(now, game)
        else:
            self.check(now, game)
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
        elif getattr(self.game, "wont_close", False):                      # open and scrolled down cost the whole list; Dec 28: so
            lost, why = True, "a menu in the game won't close"        # did the floor list, whose X did nothing for 7 minutes)
        self.fails, self.why = self.fails + 1, why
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
        if self.meanwhile():                                         # only the stand-in's trouble: the current task goes on waiting
            self.log(f"Farming: couldn't farm {self.meanwhile()} meanwhile: {why}.")
            self.stand_in(None)
            self.no_sub, self.ready = (now // 1800 + 1) * 1800, False      # the next time the stars move
            return True
        if not self.on or self.finished or not self.task() or (self.owe_untick and not self.contracting()):
            self.next = now + 900                                    # nothing to skip: ask for help once, keep trying
            if self.doing() and "star" in (self.doing()["kind"], self.task()["kind"]):
                self.next = min(self.next, self.rotation(now))       # never miss the stars moving (Dec 28: 10 min late)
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
        go = self.choose(now, game)
        if go is None:
            return self.again(now, "couldn't read the floor list")
        t = self.doing()
        climb = t["kind"] == "climb" and not self.finished
        if self.climbing and not climb:
            if not game.set_floor_auto(False):
                return self.again(now, "couldn't switch the floors' Auto button off")
            self.climbing = False
            self.save()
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
            if c["full"] and not self.reopened:                      # done already, but only taken when the menu opens
                self.reopened, self.next = True, now + CONTRACT_AGAIN
                return True
            self.reopened = False
            go = c["floor"] or (self.contract[1] if self.contract and self.contract[0] == c["number"] else None)
            if go is None:
                return self.again(now, "couldn't read which floor the contract needs")
        elif t["kind"] != "star":
            ways = self.floors(t) or [None]
            if t["kind"] == "climb":
                on = game.floor() if climb else t["goal"]            # (reached, and nothing after it: it stays there)
                if on is None:
                    return self.again(now, "couldn't read the floor list")
                if climb and self.begin(t, on, now):
                    return True                                      # it's there already
                ways = [on]
            go = ways[-1]
            if len(ways) > 1:
                now_on = game.floor()
                if now_on is None:
                    return self.again(now, "couldn't read the floor list")
                go = now_on if now_on in ways else go
        at = game.floor(go) if go and not climb else go              # (climbing: the Auto button does the travelling)
        if at == 0 and go and not c and t["kind"] != "star":         # locked: the deepest of its floors that isn't?
            deep = game.deepest() if len(ways) > 1 else 0
            if deep is None:
                return self.again(now, "couldn't read the floor list")
            if deep >= ways[0]:
                go = max(f for f in ways if f <= deep)
                at = game.floor(go)
            elif not self.meanwhile():                               # none: it waits, and something else is farmed
                self.next = now if now - self.shut_t > 60 else now + RETRY
                self.shut, self.shut_t = ways, now
                return True
        if go and at != go:
            return self.again(now, f"floor {go} is locked" if at == 0 else f"couldn't get to floor {go}")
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
        if climb:
            if not game.set_floor_auto(True):
                return self.again(now, "couldn't switch the floors' Auto button on")
            if not self.climbing:
                self.climbing = True
                self.save()
        elif go:                                                     # you left it on? The mine would wander off. (Not worth a
            game.set_floor_auto(False)                               # retry: it's looked at again with the next set-up)
        if go and go != self.where:
            self.log(f"Farming: {self.star} stars on floor {go}." if self.star else f"Farming: \"{title(t)}\" on floor {go}.")
        self.where = go or self.where
        self.ready, self.setup_t, self.fails, self.next, self.nagged, self.blocked = True, now, 0, now, False, None
        self.save()
        return True

    @staticmethod
    def floors(t):
        """The floors a task can be farmed on; None = any floor will do, or it finds its own."""
        f = t.get("floor") or SPECIAL.get(t.get("item"), {}).get("floor")
        return None if t["kind"] in OWN_FLOOR else [f] if f else readers.FLOORS.get(t.get("item"))

    def choose(self, now, game):
        """The current task, or what's farmed while it can't be reached (each star is always somewhere: when it's on no
        floor in the list, it's on a locked one). -> its star's floor; 0: it isn't a star, or there's nothing. None: unreadable."""
        t = self.task()
        star, item = t["kind"] == "star", t.get("item") or KINDS[t["kind"]]
        if star:
            go = game.star_floor(item)
        elif self.shut:
            go = game.deepest()
            go = go if go is None else int(go >= self.shut[0])
        else:
            go = 1                                                   # as far as we know: it shows on the way there
        if go is None:
            return None
        i = extra = None
        if not go:
            got = self.instead(now, game)
            if got is None:
                return None
            i, extra, floor = got
            if i == self.at:                                         # the stars moved between the two looks
                go = floor
        if go:
            if self.out:
                self.log(f"Farming: {item} can be reached again.")
            self.shut = None
            self.stand_in(None)
            return go if star else 0
        out = f"{item} is probably on a locked floor" if star else (
            f"floor {self.shut[0]} is locked" if len(self.shut) == 1 else f"every floor with {item} is locked")
        news = (i, extra, out) != (self.sub, self.star, self.out)
        self.stand_in(i, extra, out)
        if news:
            self.log(f"Farming: {out} right now - " + (f"farming {self.meanwhile()}" if self.meanwhile() else "waiting") + f" {self.until()}.")
        if not self.meanwhile():
            self.where = 0
        return floor

    def instead(self, now, game):
        """What to farm while the current task can't be reached -> (task or None, star or None, its star's floor), or None
        if the floor list can't be read. For a star, another star's task goes first."""
        if now < self.no_sub:
            return None, None, 0
        main, on, deep = self.task(), game.stars_now(), None
        if on is None:
            return None
        if main["kind"] == "star" and main["item"] in on:
            return self.at, None, on[main["item"]]
        below = [] if self.finished else list(range(self.at + 1, len(self.tasks)))
        if main["kind"] == "star":
            below.sort(key=lambda i: self.tasks[i]["kind"] != "star")
        for i in below:
            t = self.tasks[i]
            if t["kind"] == "star" and t["item"] in on:
                return i, None, on[t["item"]]
            if t["kind"] in ("star", "contracts"):                   # (Contracts: its box would have to be ticked and unticked)
                continue
            ways = self.floors(t)
            deep = game.deepest() if ways and deep is None else deep
            if ways and deep is None:
                return None
            if not ways or ways[0] <= deep:
                return i, None, 0
        had = [t["item"] for t in reversed(self.tasks[:self.at]) if t["kind"] == "star"]
        star = next((s for s in had + readers.STARS if s in on), None)      # the list's own stars first, the latest one before
        return None, star, on.get(star, 0)

    def begin(self, t, value, now):
        """The first good reading of a task sets its starting point. -> True if the goal is already reached."""
        self.spent(t, value, now)
        if self.start is None:                                       # (skipped before? Then it goes on from there)
            self.start = value - (self.got[self.at if self.sub is None else self.sub] if t.get("count") in ("more", "done") else 0)
            self.save()
        if self.left(t, value) <= 0:
            self.reached(t, value)
            return True
        return False

    # ---------------------------------------------------------------- what you spend
    @staticmethod
    def key(t):
        """What a task counts, if that can be spent, else None."""
        if t["kind"] in ("level", "climb") or (t["kind"] == "contracts" and t.get("count") in ("done", "number")):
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
        self.on_count(t, value)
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

    def bought(self, key, n, now):
        """The helper itself has just spent exactly n on an upgrade (todo.py)."""
        if key in self.have:
            self.have[key] = [max(0, self.have[key][0] - n), now, self.have[key][2]]
        self.drops.pop(key, None)
        self.counts = [] if key is not None and key == self.key(self.doing()) else self.counts        # the pace is measured anew
        self.lower(key, n, "the upgrade took")

    def lower(self, key, n, who="you spent about"):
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
            self.log(f"Farming: {who} {short(n)} {what}. " + (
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
            c = game.contract()
            return (None if c is None else c["number" if t.get("count") in ("done", "number") else "points"]), c
        if k == "climb":
            return game.floor(), None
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
        starry = "star" in (t["kind"], self.task()["kind"])
        if self.finished or (self.out and self.sub is None):         # end of the list: keep its last farming going; or
            self.ready, self.next = False, now + SETUP_EVERY         # nothing to count (still armed: the bombing goes on)
            if starry:
                self.next = min(self.next, self.rotation(now))
            return True
        value, c = self.measure(t, game)
        if c:
            self.tally.seen(c["number"], now, c["floor"], c.get("need"))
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
        if same and c["full"] and not self.reopened:                 # enough bars, but they're only taken when the menu opens
            self.reopened, self.next = True, now + CONTRACT_AGAIN
            return True
        self.reopened = False
        self.value = value
        if self.mine() is not None:
            self.last[self.mine()] = value
        self.keep_count(t, value, now)
        self.next = now + self.wait(t, value, now)
        # Dylan's rule: with Auto Complete ticked, the same number means this contract isn't finished yet - stay
        if c and c["auto"] and self.contract and c["number"] != self.contract[0] and c["floor"]:
            go = c["floor"]                                          # the next contract: its red up-arrow
            if go != self.where and not game.follow(c["number"], go):
                self.ready, self.next = False, now
                return True
            self.contract = (c["number"], go)
            if go != self.where:
                self.log(f"Farming: \"{title(t)}\" on floor {go}.")
            self.where = go
        elif c and (not c["auto"] or self.contract is None or c["number"] != self.contract[0]):
            self.ready, self.next = False, now
        elif t["kind"] == "climb" and not game.set_floor_auto(True):
            self.ready, self.next = False, now
        elif t["kind"] == "climb" and value != self.where:
            self.log(f"Farming: \"{title(t)}\" on floor {value}.")
            self.where = value
            if self.sub is not None:                                 # it's a stand-in: is the waiting task's floor open now?
                self.ready, self.next = False, now
        elif now - self.setup_t >= SETUP_EVERY or (starry and self.rotation(self.setup_t) <= now):
            self.ready, self.next = False, now
        elif starry:
            self.next = min(self.next, self.rotation(now))
        return True

    def keep_count(self, t, value, now):
        """The pace over the last 10 minutes: the newest count minus the oldest, divided by the time between.
        One small sum per check (every 15 to 60 s); there's nothing to add up.
        A task that was farmed before starts with the pace it had then, and goes over to the new one in the first 10 minutes."""
        c, i = self.counts, self.mine()
        if c and value < c[-1][1]:                                   # some was spent: count anew
            c.clear()
        if not c:
            self.brought = self.paces[i][0] if i is not None and self.paces[i] else None
        elif i is not None:
            self.spans[i] += min(SETUP_EVERY + 60, max(0.0, now - c[-1][0]))      # (longer: the helper was paused)
        c.append((now, value))
        window = PACE_SLOW if t["kind"] in ("star", "contracts", "level", "climb") else PACE
        while len(c) > 2 and c[1][0] <= now - window:
            c.pop(0)
        took, got = now - c[0][0], value - c[0][1]
        self.rate = got / took if took >= PACE_MIN and got > 0 else None
        if self.brought and (self.rate or took < window):            # (nothing at all for that long: it's no pace any more)
            k = min(1.0, took / PACE) if self.rate else 0.0
            self.rate = self.brought * (1 - k) + (self.rate or 0) * k
        if self.rate and took >= PACE_MIN and i is not None:
            self.paces[i] = [self.rate, now]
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
        old = " at its last pace" if self.brought and c[-1][0] - c[0][0] < PACE_MIN else ""
        when = time.strftime("%a %b %d, %I:%M %p", time.localtime(end)).replace(" 0", " ").replace(", 0", ", ")
        return f"{pace(rate)}: about {span(left)} left{old}, done around {when}" if left > 0 else f"{pace(rate)}: done any moment now"

    def wait(self, t, value, now):
        """How long until the next look: half the time that's left at the rate seen so far."""
        if t["kind"] in CHEAP:
            return FAST
        if t["kind"] == "climb":
            return CLIMB_EVERY
        if t["kind"] == "contracts":
            return SETUP_EVERY if t.get("bombing") == "rainbow" else CONTRACT_EVERY      # (rainbow floors: see bombed)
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
            self.renew(i)
            self.marks[i] = "done"
            for name in ("tasks", *ROW):
                row = list(getattr(self, name))
                row.insert(at, row.pop(i))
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
        self.park()
        if mark == "done":
            self.renew(self.at)
        self.marks[self.at] = mark
        self.fresh()
        if self.at + 1 < len(self.tasks):
            self.at += 1
            self.log(f"Farming: next, \"{title(self.task())}\".")
        elif self.repeat and self.worked:
            self.at = 0
            self.from_zero()
            self.log("Farming: list finished - starting again from the top.")
        else:
            self.finished, self.have, self.drops = True, {}, {}
            why = " (every goal was already reached, so repeating it would do nothing)" if self.repeat else ""
            self.notify(f"Farming list finished{why}. Keeping the last task going.")
        self.save()

    def progress(self, i):
        """How far task i is, for the screens: value (its count), got (of a "more" task: how much so far), left, part (0 to 1:
        of a "reach" task its count out of the goal), eta (at its pace now, or its last one), span (how long it was farmed). What isn't known is left out."""
        t, d = self.tasks[i], {}
        mine = self.on and i == self.mine() and self.value is not None and not self.finished
        if self.spans[i] >= 60:
            d["span"] = span(self.spans[i])
        if i < self.at or self.finished:
            return d
        had, start, more = self.have.get(self.key(t)) if self.key(t) else None, self.starts[i], t.get("count") in ("more", "done")
        value = self.value if mine else had[0] if had else self.last[i]
        if more:
            got = self.got[i] if start is None else None if value is None else max(0, value - start)
            left, part = None if got is None else t["goal"] - got, None if got is None else got / t["goal"]
            if start is None and (mine or not got):                  # not begun
                left = part = got = None
            if got is not None:
                d["got"] = short(got)
        else:
            left = None if value is None else t["goal"] - value
            part = None if value is None else value / t["goal"]
        if value is not None:
            d["value"] = short(value)
        if left is not None:
            d["left"] = short(max(0, left))
        elif mine:
            d["left"] = short(max(0, self.left(t, value)))
        if part is not None:
            d["part"] = round(min(1.0, max(0.0, part)), 4)
        rate = self.rate if mine and self.rate else self.paces[i][0] if self.paces[i] else None
        if rate and left is not None and 0 < left / rate < 366 * 86400:
            d["eta"] = span(left / rate)
        return d

    def summary(self):
        """The list as plain data, for the phone and the window. Only on the helper's own thread."""
        out = []
        for i, t in enumerate(self.tasks):
            d = {"id": self.ids[i], "title": title(t), "mark": self.marks[i], "task": dict(t), "now": self.on and i == self.at, **self.progress(i)}
            if self.on and i == self.sub:
                d["meanwhile"] = True
            out.append(d)
        why = ""
        if self.on and self.out:
            why = self.out[0].upper() + self.out[1:] + " right now, so " + (
                f"the helper farms {self.meanwhile()}" if self.meanwhile() else "the helper waits")
            why += f" {self.until()}."
        return {"on": self.on, "repeat": self.repeat, "finished": self.finished, "at": self.at, "status": self.status(), "why": why,
                "eta": self.estimate(), "tasks": out, "skip_to": self.skip_to, "can_skip": self.can_skip()}

    def status(self):
        """One line about the current task."""
        t = self.task()
        if not self.on or not t:
            return "Off"
        if self.finished:
            return "List finished - keeping the last task going"
        if self.waiting and not self.ready:
            return "Waits until you leave the game"
        if self.fails:
            return f"{self.why[0].upper()}{self.why[1:]} - trying again"
        if self.out:
            s = self.doing()
            return (f"{self.out[0].upper()}{self.out[1:]}. " + (f"Meanwhile {self.meanwhile()}" if self.meanwhile() else "Waiting")
                    + ("" if self.value is None else f": {short(self.value)} now, {short(max(0, self.left(s, self.value)))} to go"))
        if self.value is None:
            return "Getting set up"
        return f"{short(self.value)} now, {short(max(0, self.left(t, self.value)))} to go"
