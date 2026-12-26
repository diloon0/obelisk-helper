"""Farming instructions sent from another computer (Augury), as small files.

Augury sends a file with Tailscale ("tailscale file cp <file> <this PC>:"); Tailscale puts it in this PC's
Downloads folder. The helper looks there every few seconds for  obelisk_farm*.json , checks it, changes the
farming list, and moves the file to data/farm_inbox/.

During work-lock hours nothing is read: not the file, not even the folder. What arrives then waits.

The file:
  {"obelisk_farm": 1,                        the version of this format
   "id": "20261223-174500-a1b2",             letters, digits, - and _ ; the same id is only ever used once
   "where": "end",                           end | next (right after the current task) | replace (the whole list)
   "tasks": [{"kind": "vein", "item": "Beach Veins", "goal": "500", "count": "more",
              "floor": null, "bombing": "auto", "bomb": "veinmorpher"}],
   "on": true, "repeat": false}              both optional: left out = stays as it is

A task has the same parts as in farming.py; a goal may also be text like "200m". Only choices the Farming
tab offers are accepted, and a file is used whole or not at all: one bad task and nothing changes.
"""
import glob, json, os, re, shutil, time
import farming, readers, worklock

HERE = os.path.dirname(os.path.abspath(__file__))
DONE = os.path.join(HERE, "data", "farm_inbox")
PATTERN = "obelisk_farm*.json"
EVERY = 5.0                       # s between looks
MAX_BYTES, MAX_TASKS = 64_000, 50
WHERE = ("end", "next", "replace")
COUNTS = {"contracts": ("done", "number", "points"), "level": ("total",), "climb": ("total",)}
COUNTS_ELSE = ("total", "more")


class Bad(Exception):
    """The file can't be used; the text says why."""


def downloads():
    """This user's Downloads folder (it may have been moved)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            return os.path.expandvars(winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0])
    except OSError:
        return os.path.join(os.path.expanduser("~"), "Downloads")


def _pick(value, choices, what):
    """The choice that was meant (capitals don't matter)."""
    for c in choices:
        if isinstance(value, str) and value.strip().lower() == c.lower():
            return c
    raise Bad(f"unknown {what} {str(value)[:40]!r}")


def task(d):
    """A task made of known parts only."""
    if not isinstance(d, dict):
        raise Bad("a task isn't written as a task")
    kind = _pick(d.get("kind"), farming.KINDS, "kind")
    its = farming.items(kind)
    goal = d.get("goal")
    goal = farming.parse(goal) if isinstance(goal, (str, int, float)) and not isinstance(goal, bool) else None
    counts = COUNTS.get(kind, COUNTS_ELSE)
    bombing = _pick(d.get("bombing") or "none", farming.BOMBING, "bombing")
    floor = d.get("floor")
    if floor is not None and type(floor) is not int:
        raise Bad("a floor isn't a whole number")
    t = {"kind": kind, "item": _pick(d.get("item"), its, farming.KINDS[kind].lower()) if its else None, "goal": goal,
         "count": _pick(d.get("count") or counts[0], counts, "way of counting"),
         "floor": None if kind in farming.OWN_FLOOR else floor, "bombing": bombing,
         "bomb": _pick(d.get("bomb"), readers.BOMB_NAMES, "bomb") if bombing == "auto" else None}
    why = farming.problem(t)
    if why:
        raise Bad(why)
    return t


def parse(raw):
    """The file's bytes -> {id, where, tasks, on, repeat}. Raises Bad."""
    try:
        d = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise Bad("it isn't readable JSON") from None
    if not isinstance(d, dict) or type(d.get("obelisk_farm")) is not int:
        raise Bad("it isn't a farming instruction")
    if d["obelisk_farm"] != 1:
        raise Bad("it's written for another version of the helper")
    if not isinstance(d.get("id"), str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", d["id"]):
        raise Bad("it has no proper id")
    ts = d.get("tasks", [])
    if not isinstance(ts, list) or len(ts) > MAX_TASKS:
        raise Bad(f"the tasks must be a list of at most {MAX_TASKS}")
    out = {"id": d["id"], "where": _pick(d.get("where") or "end", WHERE, "place"), "tasks": []}
    for i, t in enumerate(ts, 1):
        try:
            out["tasks"].append(task(t))
        except Bad as e:
            raise Bad(f"task {i}: {e}") from None
    for k in ("on", "repeat"):
        if d.get(k) is not None and type(d[k]) is not bool:
            raise Bad(f'"{k}" must be true or false')
        out[k] = d.get(k)
    if not out["tasks"] and (out["where"] == "replace" or (out["on"] is None and out["repeat"] is None)):
        raise Bad("it has no tasks")
    return out


def apply(farm, d):
    """Change the list. Only on the helper's own thread."""
    new = d["tasks"]
    if new and d["where"] == "replace":
        farm.set_tasks(new)
        farm.rewind()                                     # from its top, wherever the old list was
    elif new:
        i = farm.at + 1 if d["where"] == "next" and farm.tasks else len(farm.tasks)
        farm.set_tasks(farm.tasks[:i] + new + farm.tasks[i:])
    if d["repeat"] is not None:
        farm.set_repeat(d["repeat"])
    if d["on"] is not None and d["on"] != farm.on:
        farm.switch(d["on"])


class Inbox:
    def __init__(self, farm, log, tell=lambda text: None, folder=None, done=None):
        self.farm, self.log, self.tell = farm, log, tell
        self.folder, self.done = folder or downloads(), done or DONE
        self.next, self.sizes = 0.0, {}

    def check(self, now):
        """Look for new instructions, at most every EVERY s, and never during work-lock hours."""
        if worklock.in_hours(now) or now < self.next:
            return
        self.next = now + EVERY
        sizes = {}
        for path in sorted(glob.glob(os.path.join(glob.escape(self.folder), PATTERN))):
            try:
                st = os.stat(path)
                sizes[path] = (st.st_size, st.st_mtime_ns)
                if sizes[path] == self.sizes.get(path):   # unchanged since the last look: it's all there
                    self.take(path, st.st_size)
            except OSError:
                continue                                  # still being written or just moved: next time
        self.sizes = sizes

    def take(self, path, size):
        name = os.path.basename(path)
        try:
            if size > MAX_BYTES:
                raise Bad("it's far too big")
            with open(path, "rb") as f:
                d = parse(f.read(MAX_BYTES + 1))
            kept = os.path.join(self.done, d["id"] + ".json")
            if os.path.exists(kept):
                raise Bad("it was already used")
        except Bad as e:
            self.put_away(path, os.path.join(self.done, "not_used", f"{time.strftime('%Y%m%d_%H%M%S')}_{name}"))
            self.log(f"Farming: didn't use the instructions in {name}: {e}. The list is unchanged.")
            if str(e) != "it was already used":
                self.tell(f"Farming instructions couldn't be used: {e}.")
            return
        self.put_away(path, kept)                         # first, so it can never be used twice
        apply(self.farm, d)
        n = len(d["tasks"])
        what = [f"{n} task{'s' * (n != 1)} " + {"end": "added at the end", "next": "added after the current one",
                                              "replace": "replaced the list"}[d["where"]]] if n else []
        what += [f"repeat {'on' if d['repeat'] else 'off'}"] if d["repeat"] is not None else []
        self.log(f"Farming: instructions received: {', '.join(what + ['the list is ' + ('on' if self.farm.on else 'off')])}.")
        for t in d["tasks"]:
            self.log(f"Farming:   {farming.title(t)}")

    @staticmethod
    def put_away(path, to):
        os.makedirs(os.path.dirname(to), exist_ok=True)
        shutil.move(path, to)
