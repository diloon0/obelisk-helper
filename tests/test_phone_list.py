"""Changing the farming list from the phone: what each button does, what's refused, lockdown, and a busy helper.
Pretend helper; everything written goes to a scratch folder."""
import json, os, random, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], "--no-lock"]
sys.path[:0] = [HERE, os.path.join(HERE, "tests")]
import farming, inbox, phone, phone_list      # noqa: E402
farming.FILE = os.path.join(tempfile.mkdtemp(), "farm_tasks.json")
from test_farming import T      # noqa: E402

N = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo"]


def farm(n=5, at=0, marks=None, on=True, **k):
    f = farming.Farm(lambda m: f.logs.append(m), path=os.path.join(tempfile.mkdtemp(), "farm.json"))
    f.logs, f.done = [], []
    f.on_done = lambda *a: f.done.append(a)
    f.set_tasks([T("star", 100 + i, N[i]) for i in range(n)])
    f.at, f.on, f.marks = at, on, list(marks or ["skipped"] * at + [""] * (n - at))
    f.start = 7
    f.__dict__.update(k)
    return f


def do(f, **d):
    return phone_list.apply(f, {"rev": phone_list.rev(f), **d})


def no(f, **d):
    was = json.dumps([f.tasks, f.marks, f.at, f.on, f.repeat, f.finished, f.start])
    try:
        do(f, **d)
    except phone_list.Refused as e:
        assert json.dumps([f.tasks, f.marks, f.at, f.on, f.repeat, f.finished, f.start]) == was, "refused, but something changed"
        return str(e)
    raise AssertionError(f"not refused: {d}")


names = lambda f: [t["item"] for t in f.tasks]      # noqa: E731

# --- what Dylan asked for: skip the current task, then put it at the bottom
f = farm()
assert do(f, do="skip", i=0) == 'Skipped "Aries stars: reach 100".'
assert f.at == 1 and f.marks[0] == "skipped" and not f.done
assert "bottom" in do(f, do="move", i=0, to="bottom")
assert names(f) == ["Taurus", "Gemini", "Cancer", "Leo", "Aries"] and f.at == 0 and f.marks == [""] * 5      # it's still to come again
assert f.task()["item"] == "Taurus"
for _ in range(4):
    f.reached(f.task(), 999)
assert f.task()["item"] == "Aries" and not f.finished          # and gets its turn
again = farming.Farm(path=f.path)
assert names(again) == names(f) and again.at == 4              # saved

# the task being farmed carries on undisturbed by a move
f = farm(at=2, value=50)
do(f, do="move", i=0, to="bottom")
assert f.at == 1 and f.task()["item"] == "Gemini" and f.start == 7 and f.value == 50 and f.marks == ["skipped", "", "", "", ""]
do(f, do="move", i=0, to="next")
assert names(f) == ["Gemini", "Taurus", "Cancer", "Leo", "Aries"] and f.at == 0 and f.start == 7
do(f, do="move", i=3, to="up"); assert names(f)[2:4] == ["Leo", "Cancer"]
do(f, do="move", i=1, to="down"); assert names(f) == ["Gemini", "Leo", "Taurus", "Cancer", "Aries"]
do(f, do="move", i=4, to="next"); assert names(f)[:2] == ["Gemini", "Aries"]
assert f.task()["item"] == "Gemini" and f.start == 7
# never above the current task (it would be passed over), never the current one itself
f = farm(at=1)
for d in ({"i": 2, "to": "up"}, {"i": 4, "to": "down"}, {"i": 4, "to": "bottom"}, {"i": 2, "to": "next"}, {"i": 1, "to": "bottom"}, {"i": 0, "to": "up"},
          {"i": 0, "to": "down"}, {"i": 2, "to": "x"}, {"i": 2}):
    if d == {"i": 4, "to": "bottom"} or d == {"i": 2, "to": "next"}:
        do(f, do="move", **d); assert names(f) == N[:5]        # already there
    else:
        no(f, do="move", **d)
# the list was finished: what's moved below starts
f = farm(3, at=2, marks=["skipped", "done", "done"], finished=True)
no(f, do="skip", i=2)
do(f, do="move", i=0, to="bottom")
assert not f.finished and f.task()["item"] == "Aries" and f.start is None and f.marks == ["done", "done", ""], f.marks

# skipping: only the current one, and never into nothing
f = farm(3, at=1)
no(f, do="skip", i=0); no(f, do="skip", i=2)
f.on = False; no(f, do="skip", i=1)
f = farm(3, at=2); assert "last task" in no(f, do="skip", i=2)
f = farm(3, at=2, repeat=True, worked=True); do(f, do="skip", i=2); assert f.at == 0 and not f.finished
f = farm(3, at=2, repeat=True, worked=False); no(f, do="skip", i=2)

# removing
f = farm(at=2); do(f, do="remove", i=0); assert f.at == 1 and f.task()["item"] == "Gemini" and f.start == 7
do(f, do="remove", i=1); assert f.task()["item"] == "Cancer" and f.start is None       # the current one: the next takes over
do(f, do="remove", i=2); assert names(f) == ["Taurus", "Cancer"] and "last task" in no(farm(3, at=2), do="remove", i=2)
f = farm(1); do(f, do="remove", i=0); assert f.tasks == [] and not f.on

# adding and changing: the same checks as for instructions from Augury
new = {"kind": "star", "item": "virgo", "goal": "20k", "count": "more", "bombing": "none"}
f = farm(3, at=1); do(f, do="add", task=new, where="next")
assert names(f) == ["Aries", "Taurus", "Virgo", "Gemini"] and f.at == 1 and f.start == 7 and f.tasks[2]["goal"] == 20000
do(f, do="add", task=new, where="bottom"); assert names(f)[-1] == "Virgo"
f = farm(2, at=1, marks=["done", "done"], finished=True); do(f, do="add", task=new); assert f.task()["item"] == "Virgo" and not f.finished
f = farm(0, on=False); do(f, do="add", task=new); assert len(f.tasks) == 1 and not f.on
do(f, do="switch", on=True); assert f.on
for bad in ({}, None, 5, {**new, "goal": "lots"}, {**new, "goal": "-5"}, {**new, "item": "Sun"}, {**new, "kind": "gems"}, {**new, "bombing": "auto"},
            {**new, "count": "done"}, {**new, "goal": "1e999"}, {"kind": "ore", "item": "Tin", "goal": 5, "floor": 999}, {**new, "goal": True}):
    f = farm(3); why = no(f, do="add", task=bad); assert why.endswith(".") and why[0].isupper(), why
    no(f, do="change", i=1, task=bad)
f = farm(3, at=1)
do(f, do="change", i=2, task=new); assert f.start == 7 and names(f)[2] == "Virgo"
do(f, do="change", i=1, task=new); assert f.at == 1 and f.start is None and f.marks[1] == ""
no(f, do="change", i=0, task=new)
f = farm(1); f.set_tasks([dict(f.tasks[0]) for _ in range(inbox.MAX_TASKS)]); assert "full" in no(f, do="add", task=new)

# switches
f = farm(3, at=1); do(f, do="switch", on=False); assert not f.on and f.at == 1
do(f, do="repeat", on=True); assert f.repeat
do(f, do="rewind"); assert f.at == 0 and f.marks == ["", "", ""]
no(f, do="switch", on="yes"); no(f, do="repeat"); no(farm(0, on=False), do="switch", on=True); no(farm(0, on=False), do="rewind")

# another list than the one on the screen, or nonsense: nothing happens
f = farm(3); old = phone_list.rev(f)
f.reached(f.task(), 999)                                       # a task got done just before the tap
try:
    phone_list.apply(f, {"rev": old, "do": "skip", "i": 0}); raise AssertionError
except phone_list.Refused as e:
    assert str(e) == phone_list.CHANGED and f.at == 1
for d in ({}, {"do": "x"}, {"do": "x", "i": 0}, {"do": "skip", "i": True}, {"do": "remove", "i": 99}, {"do": "remove", "i": -1}, {"do": "remove", "i": "0"},
          {"do": ["skip"], "i": 0}, {"do": "__class__", "i": 0}):
    no(f, **d)
f.value = 5; assert phone_list.rev(f) == phone_list.rev(f)

# any mix of buttons: the task being farmed never changes by a move, nothing is lost, nothing to come is marked or passed over
rnd = random.Random(1)
for _ in range(400):
    f = farm(6, at=rnd.randrange(6))
    for _ in range(12):
        was, cur, all_ = f.at, f.task(), sorted(names(f))
        try:
            what = rnd.choice(["move", "move", "move", "skip"])
            do(f, do=what, i=rnd.randrange(6), to=rnd.choice(["up", "down", "next", "bottom"]))
            if what == "move":
                assert f.task() is cur
        except phone_list.Refused:
            assert f.task() is cur
        assert sorted(names(f)) == all_ and not any(f.marks[f.at:]) and not f.finished

# --- through the phone's door: the helper's own thread does it
lock = [False]
p = phone.Phone(tempfile.mkdtemp(), print, locked=lambda t: lock[0], send=lambda *a: 201)
p.farm = f = farm(3)
p.copy = {"beat": 0, "farm": p.farm_copy(f)}
who, go = [], [True]


def rounds():
    while go[0]:
        if go[0] == 1:
            who.append(threading.current_thread().name); f.do_orders()
        time.sleep(.01)


threading.Thread(target=rounds, name="helper", daemon=True).start()
ask = lambda **d: p.order("/list", {"rev": phone_list.rev(f), **d}, time.time())      # noqa: E731
code, r = ask(do="skip", i=0)
assert code == 200 and r["ok"].startswith("Skipped") and r["farm"]["at"] == 1 and p.copy["farm"] == r["farm"] and r["farm"]["rev"] == phone_list.rev(f)
json.dumps(r)
code, r = ask(do="skip", i=0); assert "ok" not in r and r["error"] and r["farm"]["at"] == 1
assert any("skipped" in x for x in f.logs)
ask(do="move", i=0, to="bottom"); assert any(phone.EVENTS.search(x) and "from the phone" in x for x in f.logs)
lock[0] = True; was = phone_list.rev(f)
assert ask(do="skip", i=0) == (200, {"lockdown": True}) and phone_list.rev(f) == was
lock[0] = False                                                # lockdown begins while the helper is still busy
real = p.locked; calls = []
p.locked = lambda t: calls.append(t) or len(calls) > 1
assert ask(do="skip", i=0)[1] == {"lockdown": True} and phone_list.rev(f) == was
p.locked = real
go[0] = 2; time.sleep(.05); phone.PATIENCE = .2                # busy for too long: told so, and never done later
r = ask(do="skip", i=0)[1]; assert "busy" in r["error"] and "nothing was changed" in r["error"]
go[0] = 1; time.sleep(.1); assert phone_list.rev(f) == was and f.orders.empty()
phone.PATIENCE = 20
good = phone_list.farming.Farm.set_repeat; f.set_repeat = lambda on: 1 / 0
r = ask(do="repeat", on=True)[1]; assert "log on the desktop" in r["error"]; time.sleep(.05); del f.set_repeat
assert ask(do="repeat", on=True)[1]["ok"]                      # the helper goes on
go[0] = False

# --- the form offers exactly what's accepted
c = phone_list.choices(); json.dumps(c); n = 0
for k in c["kinds"]:
    for item in k["items"] or [None]:
        for count, _ in k["counts"]:
            for b, _ in c["bombs"]:
                bombing, _, bomb = b.partition(":")
                inbox.task({"kind": k["id"], "item": item, "goal": "56" if k["id"] == "climb" else "500", "count": count, "floor": 5 if k["floor"] else None, "bombing": bombing, "bomb": bomb or None}); n += 1
assert c["last_floor"] >= 62
print(f"the list from the phone: all right ({n} different tasks from its form)")
