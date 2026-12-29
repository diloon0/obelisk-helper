"""The to-do list sets the farming goals: a changed level changes the task that farms for it. No pictures, no game;
everything written goes to a scratch folder. python tests/test_todo_goals.py"""
import os, sys, tempfile, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], "--no-lock"]
sys.path.insert(0, HERE)
import farming, stargaze as g, todo      # noqa: E402
from phone_list import Refused           # noqa: E402
TMP = tempfile.mkdtemp()
farming.FILE = todo.FILE = os.path.join(TMP, "never.json")


def T(kind, goal, item=None, count="total", bomb=None):
    return {"kind": kind, "item": item, "goal": goal, "count": count, "floor": None, "bombing": "auto" if bomb else "none", "bomb": bomb}


logs = []
td, f = todo.Todo(logs.append, os.path.join(TMP, "todo.json")), farming.Farm(logs.append, path=os.path.join(TMP, "farm.json"))
td.cards = {"Gemini": {"level": 15, "most": 20, "price": 3411}, "Capricorn": {"level": 2, "most": 20, "price": 375}, "Star Spawn Rate": {"level": 16, "most": 20, "price": 230926}}
td.counts, td.read_t = {"Gemini": 3588}, time.time()

# December 29: 20,000 typed by hand, level 16 bought for 3,411, then "to level 17" on the to-do list
td.items = [{"id": 1, "name": "Gemini", "to": 16, "buy": True}]
f.set_tasks([T("star", 20000, "Gemini", bomb="veinmorpher"), T("star", 8000, "Scorpio"), T("star", 500, "Gemini", "more")])
f.switch(True); f.starts[0], f.paces[0], f.spans[0], f.have["star/Gemini"] = 95, [.2, time.time()], 600.0, [3588, 5.0, None]
f.bought("star/Gemini", 3411, time.time()); td.cards["Gemini"].update(level=16, price=4263); td.counts["Gemini"] = 177
assert f.tasks[0]["goal"] == 16589
f.last[0] = 177; s = f.summary()["tasks"][0]; assert s["value"] == "177" and s["left"] == "16,412" and s["part"] == round(177 / 16589, 4), s
said = td.apply(f, {"do": "to", "id": 1, "to": 17}); assert said == "Gemini: to level 17. Farming goal: 4,263 Gemini stars.", said
assert f.tasks == [T("star", 4263, "Gemini", bomb="veinmorpher"), T("star", 8000, "Scorpio"), T("star", 500, "Gemini", "more")] and f.on and f.at == 0
f.have["star/Gemini"] = [212, 6.0, None]; s = f.summary()["tasks"][0]
assert (s["value"], s["left"], s["part"], s["span"], s["id"]) == ("212", "4,051", round(212 / 4263, 4), "10 min", 1) and s["eta"] == farming.span(4051 / .2), s
assert 'changed "Gemini stars: reach 16,589, autobomb Veinmorpher" to "Gemini stars: reach 4,263, autobomb Veinmorpher"' in logs[-1], logs
two = g.cost("Gemini", 16, 18)["Gemini"]; assert two > 4263
td.apply(f, {"do": "to", "id": 1, "to": 18}); assert f.tasks[0]["goal"] == two                              # up, and down again
td.apply(f, {"do": "to", "id": 1, "to": 17}); assert f.tasks[0]["goal"] == 4263
f.tasks[0]["goal"] = 9000; td.apply(f, {"do": "farm", "id": 1}); assert f.tasks[0]["goal"] == 4263 and len(f.tasks) == 3      # "Farm it" too
f.tasks[0]["goal"] = 9000; td.apply(f, {"do": "add", "name": "Gemini"}); assert td.items[0]["to"] == 18 and f.tasks[0]["goal"] == two
td.apply(f, {"do": "buy", "id": 1, "on": False}); assert f.tasks[0]["goal"] == two

# nothing that farms for it: nothing is added by itself, and a refused level changes nothing
said = td.apply(f, {"do": "add", "name": "Capricorn"}); assert said == "Capricorn to level 3 is on your list." and len(f.tasks) == 3
was = [dict(t) for t in f.tasks]
try:
    td.apply(f, {"do": "to", "id": 1, "to": 99}); raise AssertionError
except Refused:
    assert f.tasks == was

# two that need the same: the goal is enough for both
td.apply(f, {"do": "add", "name": "Star Spawn Rate"}); n = td.items[-1]["id"]
td.apply(f, {"do": "farm", "id": n}); assert f.tasks[-1]["goal"] == 230926 and f.tasks[-1]["bomb"] == "veinmorpher"
td.apply(f, {"do": "add", "title": "Drill", "costs": [["Atomic Veins", "1000"]]}); m = td.items[-1]["id"]
td.apply(f, {"do": "farm", "id": m}); assert f.tasks[-1]["goal"] == 231926 and len(f.tasks) == 4
td.apply(f, {"do": "edit", "id": m, "title": "Drill", "costs": [["Atomic Veins", "2000"]]}); assert f.tasks[-1]["goal"] == 232926

# a finished list, and tasks that are done, are left alone
f.finished = True; was = [dict(t) for t in f.tasks]; td.apply(f, {"do": "to", "id": 1, "to": 19}); assert f.tasks == was
print("to-do levels and farming goals: all right")
