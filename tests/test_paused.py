"""What goes on while the helper is paused (Dylan, Dec 24): floor bombing and shooting stars, nothing else.
Pretend game, whole ticks, nothing tapped or written.   python tests/test_paused.py [folder of menu pictures]"""
import os, sys, tempfile, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "hits", "menu_pictures")
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import farming      # noqa: E402
farming.FILE = os.path.join(tempfile.mkdtemp(), "farm_tasks.json")
import app, chores      # noqa: E402
import event_collector as ec      # noqa: E402

pics = {n: cv2.imread(os.path.join(PICS, n + ".png")) for n in ("home", "store")}
assert pics["home"] is not None and pics["store"] is not None, "no pictures in " + PICS
app.TESTING = False
sys.argv = ["x"]                                    # as in real use; every tap ends up in `did`
app.HITS = tempfile.mkdtemp()
ec.find_windows = lambda: (1, 2)
ec.capture = lambda h: pics[view[0]]
ec.find_canvas = lambda img: (369, 45, 2.041994750656168)
view, did = ["home"], []


def engine(running, **s):
    e = app.Engine({"stars_on": True, "lootbug_on": True, "freebie_on": True, "barrage_on": True, "bomber_on": True, "gifts_on": True,
                    "bomb_by_drones": False, "idle_return_on": True, "keep_game_open": False, "bomb_seq": [], **s})
    e.running, e.inbox, e.log = running, type("Box", (), {"check": lambda *a: None})(), lambda *a: None
    e.savecheck.armed = False
    e.clicks._front, e.clicks._input_age = lambda: None, lambda: 0
    e.ptr.tap, e.ptr.release = lambda *a, **k: did.append("tap"), lambda: None
    e.next_freebie = e.next_barrage = 0
    e.gem_check = e.zone_check = e.feed_floor = e.note_capture = lambda *a: None
    e.claim_freebie = lambda *a: (did.append("freebie"), setattr(e, "next_freebie", time.time() + 999))
    e.fire_barrage = lambda *a: (did.append("fire all"), setattr(e, "next_barrage", time.time() + 999))
    e.loot_bug = lambda *a: did.append("lootbug")
    e.finish_bug_popup = lambda *a: did.append("popup")
    e.fire_bombs = lambda *a: did.append("floor")
    e.back_to_mine = lambda *a: did.append("menu closed") or True
    e.gift_watch = lambda *a: did.append("gifts") if e.gifts_wanted() else None
    e.farm_list = lambda *a: did.append("farm") if e.running else None
    e.star_step = lambda *a: did.append("star")
    e.note_star_look = lambda: None
    chores.lootbug = lambda img, L: (100, 100)
    chores.lootbug_still = lambda img, L, f: f
    did.clear()
    return e


def ticks(e, n=40):
    t = time.time()
    for k in range(n):                              # 40 s, a tick a second
        e.tick(t + k)
        time.sleep(0.02)
        e.chore_done_t = 0
    return set(did)


ALWAYS, EXTRA = {"star"}, {"lootbug", "freebie", "fire all", "gifts", "farm"}
got = ticks(engine(True)); assert got == ALWAYS | EXTRA, got
got = ticks(engine(False)); assert got == ALWAYS, got
e = engine(False); e.bomb_pending = time.time(); e.tick(time.time()); assert did == ["floor"], did       # a rainbow floor
e = engine(False); assert ticks(e, 3) and e.status == "Paused (except shooting stars and floor bombing)", e.status
e = engine(False, stars_on=False, bomber_on=False); assert ticks(e, 3) == set() and e.status == "Paused", e.status
view[0] = "store"                                   # a menu left open
got = ticks(engine(True, gifts_on=False)); assert "menu closed" in got, got
e = engine(False); got = ticks(e); assert got == ALWAYS, got
e.running = True; did.clear(); e.tick(time.time() + 100); assert "menu closed" not in did       # it gets its 5 s again
view[0] = "home"
for flag, what in (("freebie_force", "freebie"), ("barrage_force", "fire all")):      # the buttons on the Controls tab
    e = engine(False); setattr(e, flag, True); got = ticks(e); assert got == ALWAYS | {what}, got
e = engine(False); e.savecheck.held = True; got = ticks(e); assert got == set(), got           # the wrong save: nothing at all
e = engine(False); e.gem_check = lambda *a: setattr(e.savecheck, "held", True); got = ticks(e, 5); assert got == set(), got
print("paused: all right", flush=True)
os._exit(0)
