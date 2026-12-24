"""Instructions sent from Augury: read, checked, put in the list - and left alone in work-lock hours. Scratch folders only."""
import datetime, json, os, sys, tempfile
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], "--no-lock"]
sys.path[:0] = [HERE, os.path.join(HERE, "tests")]
import farming, inbox, worklock      # noqa: E402

TMP = tempfile.mkdtemp()
farming.FILE = os.path.join(TMP, "farm_tasks.json")
OPEN = datetime.datetime(2026, 12, 26, 12).timestamp()                                    # a Saturday
VEIN = {"kind": "vein", "item": "Beach Veins", "goal": "1.5k", "count": "more", "bombing": "auto", "bomb": "veinmorpher"}
STAR = {"kind": "star", "item": "Aries", "goal": 3, "count": "more"}
GOLD = {"kind": "gold", "goal": "3b"}
N = [0]


class Setup:
    def __init__(self, *tasks, on=False):
        N[0] += 1
        self.dir, self.done = os.path.join(TMP, f"down{N[0]}"), os.path.join(TMP, f"done{N[0]}")
        os.makedirs(self.dir)
        self.said, self.told = [], []
        self.farm = farming.Farm(self.said.append, print, os.path.join(TMP, f"list{N[0]}.json"))
        self.farm.set_tasks([inbox.task(t) for t in tasks])
        self.farm.switch(on)
        self.box, self.t = inbox.Inbox(self.farm, self.said.append, self.told.append, self.dir, self.done), OPEN

    def send(self, d, name="obelisk_farm_1.json", **more):
        N[0] += 1
        if isinstance(d, list):
            d = {"obelisk_farm": 1, "id": f"id{N[0]}", "tasks": d, **more}
        with open(os.path.join(self.dir, name), "wb") as f:
            f.write(d if isinstance(d, bytes) else json.dumps(d).encode())
        return self

    def look(self, times=2, t=None):
        for _ in range(times):
            self.t += 6
            self.box.check(self.t if t is None else t)
        return self

    def names(self):
        return [farming.title(t).split(":")[0] for t in self.farm.tasks]

    def waiting(self):
        return sorted(os.listdir(self.dir))


# added at the end, after the current one, or instead of the list
s = Setup(STAR, GOLD, on=True).send([VEIN]).look()
assert s.names() == ["Aries stars", "Gold", "Beach Veins"] and s.farm.at == 0 and s.farm.on and not s.waiting(), s.said
assert s.farm.tasks[2] == dict(kind="vein", item="Beach Veins", goal=1500, count="more", floor=None, bombing="auto", bomb="veinmorpher")
s.send([GOLD], where="next").look()
assert s.names() == ["Aries stars", "Gold", "Gold", "Beach Veins"] and s.farm.at == 0
s.farm.at = 2
s.send([VEIN, STAR], where="replace", repeat=True).look()
assert s.names() == ["Beach Veins", "Aries stars"] and s.farm.at == 0 and s.farm.on and s.farm.repeat
s.send([], on=False).look()
assert not s.farm.on and len(s.farm.tasks) == 2
again = farming.Farm(print, print, s.farm.path)                                           # and it's all saved
assert again.tasks == s.farm.tasks and again.repeat
s = Setup().send([STAR]).look()
assert not s.farm.on and s.names() == ["Aries stars"]                                     # off stays off unless told
s = Setup().send([STAR], on=True).look()
assert s.farm.on
s = Setup(STAR, GOLD, on=True)                                                            # a finished list goes on with what's new
s.farm.at, s.farm.finished = 1, True
s.send([VEIN]).look()
assert s.farm.at == 2 and not s.farm.finished

# work-lock hours: every hour of a week; not even the folder is looked at, and nothing is said
s = Setup(GOLD).send([VEIN])
real, looked = inbox.glob.glob, []
inbox.glob.glob = lambda p: looked.append(p) or real(p)
worklock.DAYS_OFF = os.path.join(tempfile.mkdtemp(), "days_off.txt")       # this test's own list, not the real one
week = datetime.datetime(2026, 12, 21).timestamp()
locked = [week + h * 1800 for h in range(7 * 48) if worklock.in_hours(week + h * 1800)]
free = [week + h * 1800 for h in range(7 * 48) if not worklock.in_hours(week + h * 1800)]
assert len(locked) == 5 * 2 * (worklock.END_H - worklock.START_H) and len(free) == 7 * 48 - len(locked)
with open(worklock.DAYS_OFF, "w", encoding="ascii") as f:                   # a day off is like a weekend, only that day
    f.write("2026-12-24\n")
off = {datetime.datetime.fromtimestamp(t).day for t in locked if not worklock.in_hours(t)}
assert off == {24} and not any(worklock.in_hours(t) for t in free), off
os.remove(worklock.DAYS_OFF)
for t in locked + [locked[0], locked[-1] + 1799]:
    s.box.next = 0
    s.box.check(t)
assert not looked and s.waiting() == ["obelisk_farm_1.json"] and s.names() == ["Gold"] and not s.said and not s.told
end = locked[-1] + 1800                                                                   # over: what waited is used
s.box.check(end), s.box.check(end + 6)
assert looked and s.names() == ["Gold", "Beach Veins"] and not s.waiting()
s = Setup(GOLD).send([VEIN])                                                              # seen just before, not taken after it starts
s.box.check(locked[0] - 2)
s.box.next = 0
s.box.check(locked[0])
assert s.names() == ["Gold"] and s.waiting()
inbox.glob.glob = real

# used once, whole or not at all
d = {"obelisk_farm": 1, "id": "same", "tasks": [STAR]}
s = Setup().send(d).look().send(d, "obelisk_farm_1 (1).json").look()
assert s.names() == ["Aries stars"] and not s.told and not s.waiting()
s = Setup().send(json.dumps(d).encode()[:30]).look(1)                                     # half there: wait for the rest
assert s.waiting() and not s.told
s.send(d).look()
assert s.names() == ["Aries stars"] and not s.told
BAD = [b"", b"{", b"\xff\xfe\x00", b"[1]", b"[" * 60000, b" " * 70000, {"tasks": [STAR]}, {**d, "obelisk_farm": 2}, {**d, "obelisk_farm": True},
       {**d, "id": "../../x"}, {**d, "id": None}, {**d, "tasks": []}, {**d, "tasks": "x"}, {**d, "tasks": [STAR] * 51}, {**d, "where": "top"},
       {**d, "where": ["end"]}, {**d, "on": "yes"}, {**d, "tasks": [], "where": "replace", "on": True}] + [
       {**d, "tasks": [GOLD, t]} for t in (None, {}, {**STAR, "kind": ["star"]}, {**STAR, "item": "Pluto"}, {**STAR, "goal": 0}, {**STAR, "goal": True},
       {**STAR, "goal": "lots"}, {**STAR, "goal": float("nan")}, {**STAR, "goal": float("inf")}, {**STAR, "count": "points"}, {**VEIN, "bomb": "nuke"},
       {**VEIN, "bomb": None}, {**VEIN, "floor": 999}, {**VEIN, "floor": "54"}, {**VEIN, "floor": True}, {**VEIN, "bombing": "both"})]
for b in BAD:
    s = Setup(GOLD, on=True).send(b).look()
    assert s.names() == ["Gold"] and s.farm.on and len(s.told) == 1 and not s.waiting(), (str(b)[:120], s.said, s.waiting())
    assert len(os.listdir(os.path.join(s.done, "not_used"))) == 1
s = Setup().send(d, "holiday.json").send(d, "farm_tasks.json").look()                     # other files are none of its business
assert len(s.waiting()) == 2 and not s.said
assert os.path.isdir(inbox.downloads()), inbox.downloads()
print(f"instructions from Augury: all right ({len(BAD)} bad files refused, {len(locked)} locked half hours left alone)")
