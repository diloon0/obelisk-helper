"""The to-do list and its purchases: one tap or none, never with what a more important item needs, goals that follow, and the phone's
buttons. The Stargazing menu is a pretend one, made of real pictures, that scrolls. Everything written goes to a scratch folder.
python tests/test_todo.py [folder of menu pictures]"""
import json, os, sys, tempfile, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "hits", "menu_pictures")
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import event_collector as ec, farming, menus, navigate, steps, stargaze as g, todo, tools_cards      # noqa: E402
from phone_list import Refused      # noqa: E402
TMP = tempfile.mkdtemp()
farming.FILE = todo.FILE = os.path.join(TMP, "never.json")
steps.record, steps.picture = lambda *a: None, lambda *a, **k: None

# ---------------------------------------------------------------- a menu that scrolls
L = ec.Layout(tools_cards.CANVAS)
Y0, Y1 = {t: L.pt(0, g.VIEW[t][0])[1] for t in g.VIEW}, L.pt(0, g.VIEW["stars"][1])[1]
PIC = {t: [cv2.imread(os.path.join(PICS, f"stargazing_{t}@c{i}.png")) for i in range(k)] for t, k in (("stars", 6), ("upgrades", 3))}
STEP = 8 * g.NOTCH * L.s                                 # how far apart those pictures are


class Game:
    def __init__(self, tab="stars", at=0.0):
        self.tab, self.at, self.taps, self.change, self.deaf, self.home, self.buys = tab, at, [], {}, False, False, True
        self.asks, self.asked_t, self.flash = None, 0.0, 9e9            # the orange button on the Upgrades tab, and how long it stays

    def img(self):
        ps, y0 = PIC[self.tab], Y0[self.tab]
        im, h = ps[0].copy(), Y1 - y0
        off, y = self.at * g.NOTCH * L.s, 0
        i = min(int(off // STEP), len(ps) - 1)
        shift = int(round(off - i * STEP))
        im[y0:Y1] = 20
        a = ps[i][y0 + shift:Y1]
        im[y0:y0 + len(a)] = a
        if i + 1 < len(ps) and shift:
            b = ps[i + 1][max(y0, Y1 + shift - int(round(STEP))):Y1]
            b = ps[i + 1][y0:Y1][h - int(round(STEP)):][:shift]
            im[Y1 - shift:Y1 - shift + len(b)] = b
        return im

    def wheel(self, x, y, n):
        self.at = max(0, min(40 if self.tab == "stars" else 16, self.at - n))

    def tap(self, x, y, hold=.05):
        self.taps.append((x, y))
        if self.deaf:
            return
        for tab in ("stars", "upgrades"):
            if max(abs(a - b) for a, b in zip(L.pt(*menus.BUTTONS["sg_" + tab][0]), (x, y))) < 3:
                self.tab, self.at = tab, 0
                return
        hit = [c for c in seen(self.img(), L, self.tab) + seen(self.img(), L, self.tab, True) if abs(L.pt(0, c["y"] + g.SPOT[self.tab])[1] - y) < 5]
        assert len(hit) == 1 and hit[0]["lit"], "tapped beside a button, or on a dark one"
        n, c = hit[0]["name"], hit[0]
        if self.tab == "upgrades" and self.asks != n:
            self.asks, self.asked_t = n, time.time()
            return
        self.asks = None
        if self.buys:
            self.change[n] = {"level": c["level"] + 1, "price": g.price(n, c["level"] + 2), "have": c["have"] - c["price"]}


real = g.cards


def seen(img, l_, tab, asking=False):
    if GAME.asks and time.time() - GAME.asked_t > GAME.flash:
        GAME.asks = None
    return [{**c, **GAME.change.get(c["name"], {})} for c in real(img, l_, tab) if (c["name"] == GAME.asks and tab == "upgrades") == asking]


g.cards = seen
ec.look = lambda top, read, boxes=None: read(GAME.img())
stop = [False]


def nav(tab="stars", at=0.0, **k):
    global GAME
    GAME = Game(tab, at)
    GAME.__dict__.update(k)
    n = navigate.Nav(GAME, 0, L, lambda: stop[0], "test")
    n.go_to = lambda s: "stargazing_" + GAME.tab
    n.home = lambda: setattr(GAME, "home", True) or True
    n.SETTLE = .01
    return n


# every card is read, from wherever the page was left
for at in (0, 7, 23):
    r = nav("stars", at).read_cards("stars")
    assert list(r) == list(g.STARS) and r["Scorpio"]["level"] == 16 and r["Scorpio"]["price"] == 1221 and not GAME.taps, (at, r and list(r))
r = nav("stars").read_cards("upgrades")
assert set(r) == set(g.UPGRADES) and r["Star Spawn Rate"]["level"] == 15 and len(GAME.taps) == 1       # (the tab)
n = nav("upgrades"); GAME.change = {"Auto-catch Stars": {"name": None}}                 # one that was unlocked since: noticed, not mixed up
r = n.read_cards("upgrades"); assert len(r) == 6 and r["new 1"]["price"] == 10 and "Auto-catch Stars" not in r, r

# buying: one tap, on the right card
for name, lv in (("Cancer", 3), ("Scorpio", 17)):
    n = nav("stars", 11)
    got, c = n.buy(name, lv)
    assert got == "bought" and c["level"] == lv and len(GAME.taps) == 1 and list(GAME.change) == [name], (got, c, GAME.taps)
n = nav("stars"); got, c = n.buy("Double Star Chance", 10)
assert got == "bought" and c["paid"] == 25 and len(GAME.taps) == 3 and list(GAME.change) == ["Double Star Chance"], (got, c)       # (tab, buy, confirm)
# the orange button: only a flash, another price on it, or you come into the game = no second tap
n = nav("upgrades", flash=.5); assert n.buy("Double Star Chance", 10)[0] == "unsure" and len(GAME.taps) == 1
n = nav("upgrades"); tap_ = GAME.tap
GAME.tap = lambda x, y, hold=.05: [tap_(x, y), GAME.change.update({"Double Star Chance": {"price": 99}})]
assert n.buy("Double Star Chance", 10)[0] == "unsure" and len(GAME.taps) == 1
n = nav("upgrades"); tap2 = GAME.tap; GAME.tap = lambda x, y, hold=.05: [tap2(x, y), stop.__setitem__(0, True)]
try:
    n.buy("Double Star Chance", 10); raise AssertionError
except navigate.Stop:
    assert len(GAME.taps) == 1 and not GAME.change
stop[0] = False
n = nav("upgrades", buys=False); assert n.buy("Double Star Chance", 10)[0] == "unsure" and len(GAME.taps) == 2      # never a third
# not tapped: too little, another level, another price, at its highest, not found, the button goes dark just before the tap
for name, lv, change, want in (("Aries", 13, {}, "short"), ("Cancer", 4, {}, "level"), ("Cancer", 2, {}, "level"), ("Cancer", 3, {"price": 900}, "price"),
                               ("Cancer", 3, {"most": 2}, "level"), ("Cancer", 3, {"level": None}, "lost"), ("Cancer", 3, {"name": None}, "lost")):
    n = nav("stars"); GAME.change = {name: change}
    got, c = n.buy(name, lv)
    assert got == want and not GAME.taps, (name, lv, change, got)
n, looks = nav("stars"), [0]
find = n.find_card
n.find_card = lambda name: [find(name), GAME.change.update({"Cancer": {"lit": False}})][0]
assert n.buy("Cancer", 3)[0] == "lost" and not GAME.taps
# tapped, but nothing shows: never a second tap
n = nav("stars", buys=False); t0 = time.time()
assert n.buy("Cancer", 3)[0] == "unsure" and len(GAME.taps) == 1 and time.time() - t0 < 8
# you open the game: it stops, and doesn't tap
stop[0] = True
try:
    nav("stars").buy("Cancer", 3); raise AssertionError
except navigate.Stop:
    assert not GAME.taps
stop[0] = False
print("reading and buying in the pretend menu: all right")

# ---------------------------------------------------------------- the list
T = lambda kind, goal, item: dict(kind=kind, goal=goal, item=item, count="total", floor=None, bombing="none", bomb=None)      # noqa: E731


def new(*tasks, items=(), counts=None):
    logs = []
    td, f = todo.Todo(logs.append, os.path.join(tempfile.mkdtemp(), "todo.json")), farming.Farm(logs.append, path=os.path.join(tempfile.mkdtemp(), "f.json"))
    td.logs = logs
    for n, (lv, most, price) in {"Aries": (12, 20, 1746), "Cancer": (2, 20, 375), "Scorpio": (16, 50, 1221), "Leo": (3, 3, None), "Star Spawn Rate": (15, 20, 184741),
                                 "Super Star Spawn Rate": (11, 20, 110595), "Auto-catch Stars": (11, 15, 64028), "Double Star Chance": (9, 20, 25), "Gemini": (15, 20, 3411)}.items():
        td.cards[n] = {"level": lv, "most": most, "price": price}
    td.items = [{"id": k, "name": n, "to": to, "buy": b} for k, (n, to, b) in enumerate(items, 1)]
    td.counts, td.read_t = dict(counts or {}), time.time()
    if tasks:
        f.set_tasks(list(tasks))
        f.on = True
    return td, f


def no(td, f, **d):
    was = json.dumps([td.items, f.tasks])
    try:
        td.apply(f, d)
    except Refused as e:
        assert json.dumps([td.items, f.tasks]) == was
        return str(e)
    raise AssertionError(d)


# what's bought first, and what isn't
td, f = new(items=[("Scorpio", 18, True)], counts={"Scorpio": 1220}); assert not td.due()
td.counts["Scorpio"] = 1221; assert td.due()[1:] == (17, "Scorpio", 1221)
td.items[0]["buy"] = False; assert not td.due()
td, f = new(items=[("Scorpio", 16, True), ("Leo", 4, True), ("Libra", 5, True)], counts={"Scorpio": 9999, "Leo": 99999, "Libra": 9999}); assert not td.due()       # done, at its highest, unknown
# Space Veins: the first that needs them keeps them, bought by the helper or not, enough or not
two = [("Star Spawn Rate", 16, False), ("Auto-catch Stars", 12, True)]
td, f = new(items=two, counts={"Space Veins": 170000}); assert not td.due()
td, f = new(items=two[::-1], counts={"Space Veins": 170000}); assert td.due()[0]["name"] == "Auto-catch Stars"
td, f = new(items=[("Star Spawn Rate", 17, True), ("Cancer", 3, True)], counts={"Space Veins": 5, "Cancer": 400}); assert td.due()[0]["name"] == "Cancer"

# bought in the pretend menu: the count, the goal and the card follow
td, f = new(T("star", 5953, "Cancer"), items=[("Cancer", 4, True)], counts={"Cancer": 1381})
now = time.time()
f.have["star/Cancer"], f.starts[0], f.start = [1381, now, None], 1000, 1000
td.step(now, nav("stars"), f)
assert GAME.home and len(GAME.taps) == 1 and td.cards["Cancer"]["level"] == 3 and td.counts["Cancer"] == 1006, (td.cards["Cancer"], td.counts)
assert f.tasks[0]["goal"] == 5953 - 375 and f.starts[0] == 625 and f.have["star/Cancer"][0] == 1006, (f.tasks, f.starts, f.have)
assert any("bought Cancer level 3 for 375 Cancer stars, 1 more to go" in x for x in td.logs), td.logs
assert td.due()[1:] == (4, "Cancer", 469)
again = todo.Todo(print, td.path); assert (again.items, again.cards, again.counts) == (td.items, td.cards, td.counts)
# paid with one thing, the next level with another
td, f = new(items=[("Double Star Chance", 10, True)], counts={"Super Stars": 111})
td.step(time.time(), nav("stars"), f); assert td.counts["Super Stars"] == 86 and not td.due() and td.view()["items"][0]["done"]
# trouble: nothing more is bought until you've looked
for k, change in (({"buys": False}, {}), ({}, {"Cancer": {"price": 900}})):
    td, f = new(items=[("Cancer", 4, True)], counts={"Cancer": 1381})
    n = nav("stars", **k); GAME.change = change
    td.step(time.time(), n, f); assert td.halt and not td.due() and td.wants(time.time() + 1e6, 0) is None and td.view()["halt"]
    assert todo.Todo(print, td.path).halt
    td.apply(f, {"do": "resume"}); assert not td.halt and td.wants(time.time(), 0) == "read"
td, f = new(items=[("Aries", 13, True)], counts={"Aries": 5000})                  # the count was wrong: the card knows better
td.step(time.time(), nav("stars"), f); assert td.counts["Aries"] == 273 and not td.due() and not td.halt and not GAME.taps
td, f = new(items=[("Cancer", 3, True)], counts={"Cancer": 1381})
for k in range(todo.TRIES):
    assert not td.halt
    td.next = 0; n = nav("stars"); GAME.change = {"Cancer": {"name": None}}; td.step(time.time(), n, f)
assert td.halt
# levels are read again after you were in the game, and when you ask
td, f = new(items=[("Cancer", 9, True)]); t = td.read_t
assert td.wants(t + 700, t - 5) is None and td.wants(t + 700, t + 5) == "read" and td.wants(t + 20, t + 5) is None
td.apply(f, {"do": "read"}); td.step(time.time(), nav("stars"), f)
assert not td.asked and not td.strange and len(td.cards) == 17 and td.counts["Scorpio"] == 2984 and td.counts["Space Veins"] == 170180 and not td.error
td.items = [{"id": 1, "note": "x"}]; assert td.wants(t + 1e6, t + 1e5) is None

# ---------------------------------------------------------------- the phone's buttons
td, f = new(counts={"Scorpio": 300})
td.apply(f, {"do": "add", "name": "Scorpio"}); td.apply(f, {"do": "add", "name": "Scorpio"})
td.apply(f, {"do": "add", "name": "Star Spawn Rate"}); td.apply(f, {"do": "add", "note": "  buy   the pet  "})
assert [(i.get("name"), i.get("to"), i.get("buy")) for i in td.items] == [("Scorpio", 18, True), ("Star Spawn Rate", 16, False), (None, None, None)] and td.items[2]["note"] == "buy the pet"
v = td.view(); assert v["items"][0]["costs"] == [{"key": "Scorpio", "what": "Scorpio stars", "cost": 2625, "have": 300, "farm": True}] and [(m["title"], len(m["rows"])) for m in v["menus"]] == [("Stars", 11), ("Star upgrades", 6)]
assert next(r for r in v["menus"][0]["rows"] if r["name"] == "Leo")["full"] and json.dumps(v)
td.apply(f, {"do": "top", "id": 3}); td.apply(f, {"do": "down", "id": 3}); assert [i["id"] for i in td.items] == [1, 3, 2]
td.apply(f, {"do": "up", "id": 2}); td.apply(f, {"do": "to", "id": 1, "to": 20}); assert td.items[0]["to"] == 20 and [i["id"] for i in td.items] == [1, 2, 3]
td.apply(f, {"do": "buy", "id": 2, "on": True}); assert td.items[1]["buy"]
for d in ({}, {"do": "x"}, {"do": "add"}, {"do": "add", "name": "Sun"}, {"do": "add", "name": ["Leo"]}, {"do": "add", "name": "Leo"}, {"do": "add", "name": "Libra"}, {"do": "add", "note": " "},
          {"do": "add", "note": 5}, {"do": "up", "id": 1}, {"do": "top", "id": 1}, {"do": "down", "id": 3}, {"do": "remove", "id": 9}, {"do": "remove", "id": True}, {"do": "to", "id": 1, "to": 16},
          {"do": "to", "id": 1, "to": 51}, {"do": "to", "id": 1, "to": "18"}, {"do": "to", "id": 3, "to": 5}, {"do": "buy", "id": 1, "on": 1}, {"do": "buy", "id": 3, "on": True}, {"do": "farm", "id": 3}):
    why = no(td, f, **d); assert why[0].isupper() and why.endswith("."), why
td.apply(f, {"do": "remove", "id": 3}); assert len(td.items) == 2

# "Farm this": the right task, once
td, f = new(T("star", 5953, "Cancer"), T("vein", 9, "Cloud Veins"), items=[("Scorpio", 18, True), ("Star Spawn Rate", 17, False), ("Double Star Chance", 10, False), ("Cancer", 11, True)],
            counts={"Scorpio": 300, "Space Veins": 170180, "Atomic Veins": 5})
td.apply(f, {"do": "farm", "id": 1, "where": "next"})
assert [(t["item"], t["goal"]) for t in f.tasks] == [("Cancer", 5953), ("Scorpio", 2625), ("Cloud Veins", 9)] and f.at == 0 and f.tasks[1]["bombing"] == "none"
td.apply(f, {"do": "farm", "id": 1}); assert len(f.tasks) == 3
td.items[0]["to"] = 19; td.apply(f, {"do": "farm", "id": 1}); assert f.tasks[1]["goal"] == 2625 + 1614 and len(f.tasks) == 3
td.apply(f, {"do": "farm", "id": 2})
assert [(t["item"], t["goal"], t["bomb"]) for t in f.tasks[3:]] == [("Space Veins", 184741, "veinmorpher"), ("Atomic Veins", 230926, "veinmorpher")] and not any(map(farming.problem, f.tasks))
assert "Super Stars" in no(td, f, do="farm", id=3)
td.apply(f, {"do": "farm", "id": 4}); assert f.tasks[0]["goal"] == g.cost("Cancer", 2, 11)["Cancer"] and f.at == 0
td.counts["Scorpio"] = 99999; assert "enough" in no(td, f, do="farm", id=1)

# upgrades from any other menu, added by hand: planned and farmed for, never bought, and they keep what they need
td, f = new(items=[("Star Spawn Rate", 16, True)], counts={"Space Veins": 200000, "Tin ores": 5})
td.apply(f, {"do": "add", "title": " Drill  power 12 ", "menu": "Workshop", "costs": [["Space Veins", "1.5k"], ["Tin ores", "200m"], ["Skill Points", 3]]})
i = td.items[1]; assert i == {"id": 2, "title": "Drill power 12", "menu": "Workshop", "costs": {"Space Veins": 1500, "Tin ores": 200000000, "Skill Points": 3}}
assert td.due()[0]["name"] == "Star Spawn Rate" and todo.Todo(print, td.path).items == td.items
v = td.view()["items"][1]; assert v["title"] == "Drill power 12" and [c["farm"] for c in v["costs"]] == [True, True, False] and "name" not in v
td.apply(f, {"do": "farm", "id": 2}); assert [(t["kind"], t["item"], t["goal"], t["bombing"]) for t in f.tasks] == [("ore", "Tin", 200000000, "none")]
td.apply(f, {"do": "top", "id": 2}); assert not td.due()
td.apply(f, {"do": "edit", "id": 2, "title": "Drill power 13", "costs": [["Gold", "5b"]]}); assert td.due() and td.items[0] == {"id": 2, "title": "Drill power 13", "menu": "", "costs": {"Gold": 5000000000}}
td.apply(f, {"do": "farm", "id": 2}); assert f.tasks[1]["kind"] == "gold" and not any(map(farming.problem, f.tasks))
ok = {"do": "add", "title": "x", "costs": [["Gold", "5"]]}
for d in ({"title": ""}, {"title": 5}, {"costs": None}, {"costs": []}, {"costs": [["Sun", "5"]]}, {"costs": [["Gold", "lots"]]}, {"costs": [["Gold", True]]}, {"costs": [["Gold", "-1"]]}, {"costs": [["Gold"]]},
          {"costs": [[["Gold"], 5]]}, {"costs": [["Gold", 5]] * 7}, {"do": "edit", "id": 1}, {"do": "edit", "id": 99}):
    no(td, f, **{**ok, **d})
no(td, f, do="buy", id=2, on=True); no(td, f, do="to", id=2, to=4)
td.count_table({"star": {"Leo": ["7"]}, "bag": {"Skill Points": ["24"], "Unheard of": ["1"]}, "w1": {"Tin": ["43.50m", None]}})
assert (td.counts["Leo"], td.counts["Skill Points"], td.counts["Tin ores"]) == (7, 24, 43500000) and "Tin bars" not in td.counts and "Unheard of" not in td.counts
td.count_farm({"kind": "gold"}, 5.5e9); td.count_farm({"kind": "bar", "item": "Tin"}, 9); td.count_farm({"kind": "contracts"}, 9); assert td.counts["Gold"] == 5500000000 and td.counts["Tin bars"] == 9
# every menu: names of their own, paid with things that are known, all of it priced
seen_names = [n for m in todo.MENUS for n in m.names]; assert len(seen_names) == len(set(seen_names))
for n, m in todo.MENU.items():
    assert all(m.book.pay(n, lv) in todo.PAID for lv in range(2, m.book.last(n, 999) + 1)), n
assert len(td.choices()["paid"]) == len(todo.PAID)

# a broken file: set aside, never overwritten
p = os.path.join(tempfile.mkdtemp(), "todo.json"); open(p, "w").write("{oops")
td = todo.Todo(lambda m: None, p); assert not td.items and any("unreadable" in n for n in os.listdir(os.path.dirname(p)))
assert not os.path.exists(todo.FILE)

# ---------------------------------------------------------------- when the helper's rounds get to it
import types      # noqa: E402
import app      # noqa: E402
app.TESTING = False


def engine(asked=False, **k):
    td, f = new(items=[("Cancer", 3, True)], counts={"Cancer": 1381})
    f.used, did = 0.0, []
    td.asked = time.time() if asked else 0.0
    td.step = lambda now, n, farm: did.append(td.wants(now, farm.used))
    e = types.SimpleNamespace(todo=td, farm=f, running=True, dry_run=False, touching=False, bomb_pending=0.0, star_live_t=0.0, did=did, log=td.log,
                              savecheck=types.SimpleNamespace(blocking=lambda: False), at_mine=lambda *a: True, ptr=types.SimpleNamespace(release=lambda: None),
                              clicks=types.SimpleNamespace(touching=lambda: False))
    e.__dict__.update(k)
    e.go = lambda: app.Engine.todo_step(e, time.time(), 0, None, L)
    return e


e = engine(); assert e.go() and e.did == ["buy"]
for k in ({"running": False}, {"touching": True}, {"bomb_pending": 1.0}, {"star_live_t": time.time()}, {"dry_run": True}, {"savecheck": types.SimpleNamespace(blocking=lambda: True)}):
    e = engine(**k); assert not e.go() and not e.did, k
e = engine(); e.farm.stay = True; assert not e.go() and not e.did
e = engine(True, running=False); assert e.go() and e.did == ["read"]                         # paused: only what you asked for
e = engine(True, running=False, at_mine=lambda *a: False); assert not e.go() and not e.did and "paused" in e.todo.error
e = engine(True, touching=True); assert not e.go() and not e.did and "in use" in e.todo.error and not e.todo.asked
e = engine(True, star_live_t=time.time()); e.todo.asked -= todo.PATIENCE + 1; e.todo.items = []; assert not e.go() and "try again" in e.todo.error
e = engine(); e.todo.step = lambda *a: (_ for _ in ()).throw(navigate.Stop()); assert e.go() and e.todo.next > time.time()      # you came into the game
app.TESTING = True; e = engine(); assert not e.go() and not e.did
print("the to-do list: all right")
