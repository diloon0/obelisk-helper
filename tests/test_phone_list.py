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

# --- what Dylan asked for (Dec 29): any task into the "current" slot, the one before becomes the next; skipping both ways
I = lambda f, name: f.ids[names(f).index(name)]      # noqa: E731
f = farm()
assert do(f, do="current", id=I(f, "Cancer")) == '"Cancer stars: reach 103" is the current task now.'
assert names(f) == ["Cancer", "Aries", "Taurus", "Gemini", "Leo"] and f.at == 0 and f.marks == [""] * 5 and f.starts[1] == 7 and not f.done
assert do(f, do="skip", id=I(f, "Cancer")) == 'Skipped "Cancer stars: reach 103".' and names(f)[:3] == ["Aries", "Cancer", "Taurus"]
do(f, do="skip_to", to="bottom"); do(f, do="skip", id=I(f, "Aries")); assert names(f) == ["Cancer", "Taurus", "Gemini", "Leo", "Aries"]
for _ in range(4):
    f.reached(f.task(), 999)
assert f.task()["item"] == "Aries" and not f.finished          # and gets its turn
again = farming.Farm(path=f.path)
assert names(again) == names(f) and again.at == 4 and again.ids == f.ids       # saved

# the task being farmed carries on undisturbed by a move
f = farm(at=2, value=50)
do(f, do="place", id=I(f, "Aries"), before=None)
assert f.at == 1 and f.task()["item"] == "Gemini" and f.start == 7 and f.value == 50 and f.marks == ["skipped", "", "", "", ""]
do(f, do="place", id=I(f, "Taurus"), before=I(f, "Cancer")); assert names(f) == ["Gemini", "Taurus", "Cancer", "Leo", "Aries"] and f.at == 0 and f.start == 7
do(f, do="place", id=I(f, "Leo"), before=I(f, "Cancer")); assert names(f)[2:4] == ["Leo", "Cancer"] and f.value == 50
assert "current task" in do(f, do="place", id=I(f, "Aries"), before=I(f, "Gemini")) and names(f)[:2] == ["Aries", "Gemini"] and f.value is None      # above it: into its slot
assert "Gemini" in do(f, do="place", id=I(f, "Aries"), before=None) and f.task()["item"] == "Gemini"        # dragged away: the next takes over
f = farm(at=1)
for d in ({"before": 99}, {"before": "x"}, {"before": True}, {"before": I(f, "Aries")}, {"before": I(f, "Leo")}):
    assert no(f, do="place", id=I(f, "Leo"), **d) == phone_list.CHANGED                  # never among what's over
no(f, do="current", id=I(f, "Taurus"))
# the list was finished: what's put back starts
f = farm(3, at=2, marks=["skipped", "done", "done"], finished=True)
no(f, do="skip", id=I(f, "Gemini"))
do(f, do="place", id=I(f, "Aries"), before=None)
assert not f.finished and f.task()["item"] == "Aries" and f.start is None and f.marks == ["done", "done", ""], f.marks
f = farm(3, at=2, marks=["done"] * 3, finished=True); do(f, do="current", id=I(f, "Gemini")); assert not f.finished and f.at == 2 and f.marks[2] == ""

# skipping: only the current one, and never into nothing
f = farm(3, at=1)
no(f, do="skip", id=I(f, "Aries")); no(f, do="skip", id=I(f, "Gemini"))
f.on = False; no(f, do="skip", id=I(f, "Taurus"))
f = farm(3, at=2); assert "no other task" in no(f, do="skip", id=I(f, "Gemini"))
f = farm(3, at=2, repeat=True, worked=True); do(f, do="skip", id=I(f, "Gemini")); assert f.at == 0 and not f.finished
f = farm(3, at=2, repeat=True, worked=False); no(f, do="skip", id=I(f, "Gemini"))

# removing
f = farm(at=2); do(f, do="remove", id=I(f, "Aries")); assert f.at == 1 and f.task()["item"] == "Gemini" and f.start == 7
do(f, do="remove", id=I(f, "Gemini")); assert f.task()["item"] == "Cancer" and f.start is None       # the current one: the next takes over
do(f, do="remove", id=I(f, "Leo")); assert names(f) == ["Taurus", "Cancer"]
do(f, do="remove", id=I(f, "Cancer")); assert names(f) == ["Taurus"] and f.finished and not f.on     # the last one: nothing else starts
f = farm(1); do(f, do="remove", id=f.ids[0]); assert f.tasks == [] and not f.on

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
    no(f, do="change", id=f.ids[1], task=bad)
f = farm(3, at=1)
do(f, do="change", id=f.ids[2], task=new); assert f.start == 7 and names(f)[2] == "Virgo"
was = f.ids[1]; do(f, do="change", id=was, task=new); assert f.ids[1] == was and f.at == 1 and f.start is None and f.marks[1] == ""
no(f, do="change", id=f.ids[0], task=new); assert no(f, do="change", id=f.ids[1], task=new, rev="old") == phone_list.CHANGED
f = farm(3, at=1); do(f, do="add", task=new, where="now"); assert names(f) == ["Aries", "Virgo", "Taurus", "Gemini"] and f.at == 1 and f.starts[2] == 7
f = farm(1); f.set_tasks([dict(f.tasks[0]) for _ in range(inbox.MAX_TASKS)]); assert "full" in no(f, do="add", task=new)

# switches
f = farm(3, at=1); do(f, do="switch", on=False); assert not f.on and f.at == 1
do(f, do="repeat", on=True); assert f.repeat
do(f, do="rewind"); assert f.at == 0 and f.marks == ["", "", ""]
no(f, do="switch", on="yes"); no(f, do="repeat"); no(farm(0, on=False), do="switch", on=True); no(farm(0, on=False), do="rewind")

# another list than the one on the screen, or nonsense: nothing happens
f = farm(3)
f.reached(f.task(), 999)                                       # a task got done just before the tap
try:
    do(f, do="skip", id=f.ids[0]); raise AssertionError
except phone_list.Refused as e:
    assert "Only the task" in str(e) and f.at == 1
for d in ({}, {"do": "x"}, {"do": "x", "id": f.ids[1]}, {"do": "skip", "id": True}, {"do": "remove", "id": 99}, {"do": "remove", "id": -1}, {"do": "remove", "id": "1"},
          {"do": "remove", "id": None}, {"do": ["skip"], "id": f.ids[1]}, {"do": "__class__", "id": f.ids[1]}, {"do": "skip_to"}, {"do": "skip_to", "to": "top"}):
    no(f, **d)
f.value = 5; assert phone_list.rev(f) == phone_list.rev(f)

# any mix of moves: every task is still there once with its own numbers, and nothing to come is marked or passed over
rnd, moves = random.Random(1), 0
for _ in range(600):
    n = rnd.randrange(1, 7); f = farm(n, at=rnd.randrange(n)); f.starts = [100 + i for i in f.ids]; own = dict(zip(f.ids, names(f)))
    f.set_skip_to(rnd.choice(["next", "bottom"]))
    for _ in range(12):
        was, cur = list(f.ids), f.ids[f.at]
        try:
            what = rnd.choice(["place", "place", "place", "current", "skip", "done"])
            if what == "done":
                if not f.finished:
                    f.reached(f.task(), 999)
                continue
            i, j = rnd.choice(f.ids), rnd.choice([None, *f.ids]); do(f, do=what, id=i, before=j); moves += 1
            if what == "current":
                assert f.ids[f.at] == i and (was.index(cur) != f.at or f.ids[f.at + 1:f.at + 2] in ([cur], []) or i == cur)
        except phone_list.Refused:
            assert f.ids == was
        assert sorted(f.ids) == sorted(own) and dict(zip(f.ids, names(f))) == own and all(len(getattr(f, k)) == n for k in farming.ROW)
        assert f.finished or not any(f.marks[f.at:]); assert all(s in (None, 100 + i) for s, i in zip(f.starts, f.ids))
assert moves > 3000, moves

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
first = f.ids[0]; code, r = ask(do="skip", id=first)
assert code == 200 and r["ok"].startswith("Skipped") and r["farm"]["tasks"][1]["id"] == first and p.copy["farm"] == r["farm"] and r["farm"]["rev"] == phone_list.rev(f)
json.dumps(r)
code, r = ask(do="skip", id=first); assert "ok" not in r and r["error"] and r["farm"]["tasks"][1]["id"] == first
assert any("skipped" in x for x in f.logs)
ask(do="place", id=first, before=None); assert any(phone.EVENTS.search(x) and "from the phone" in x for x in f.logs)
lock[0] = True; was = phone_list.rev(f)
assert ask(do="skip", id=f.ids[0]) == (200, {"lockdown": True}) and phone_list.rev(f) == was
lock[0] = False                                                # lockdown begins while the helper is still busy
real = p.locked; calls = []
p.locked = lambda t: calls.append(t) or len(calls) > 1
assert ask(do="skip", id=f.ids[0])[1] == {"lockdown": True} and phone_list.rev(f) == was
p.locked = real
go[0] = 2; time.sleep(.05); phone.PATIENCE = .2                # busy for too long: told so, and never done later
r = ask(do="skip", id=f.ids[0])[1]; assert "busy" in r["error"] and "nothing was changed" in r["error"]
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
