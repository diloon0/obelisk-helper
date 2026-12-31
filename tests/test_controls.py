"""The window's tabs: Farming first, Controls second with its five sections; every switch saves its own setting and nothing
else. The window stays hidden, nothing is written. python tests/test_controls.py"""
import json, os, sys, tempfile
import tkinter as tk
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import farming      # noqa: E402
farming.FILE = os.path.join(tempfile.mkdtemp(), "farm_tasks.json")
import app, notify      # noqa: E402

REAL = {"rainbow_ping": False, "stars_on": True, "obs_autostart": True, "bomber_on": True, "bomb_by_drones": True, "bomb_seq": ["transmuter", "plenty"],
        "bomb_inf_n": 2, "bomb_followup": "purple", "bomb_followup_s": 5.0, "idle_return_on": True, "lootbug_on": True, "lootbug_buy": True,
        "freebie_on": True, "freebie_every_min": 15, "barrage_on": True, "barrage_every_min": 45, "keep_game_open": True, "gifts_on": True, "stats_export_on": True,
        "chimes": {"floors": "Quick chirp"}, "notify": {"floors": False, "deep_sea": False, "needs_you": True},
        "collapsed": ["chimes", "collecting", "notifications", "stars"], "farm_contracts": True, "star_farm_on": True, "floor_step": "up"}
app.SETTINGS = os.path.join(tempfile.mkdtemp(), "settings.json")
json.dump(REAL, open(app.SETTINGS, "w"))
app.Engine.start = lambda self: None
app.play_sound = lambda name: None
app.save_settings = lambda s: None


def widgets(w):
    yield w
    for c in w.winfo_children():
        yield from widgets(c)


def words(w):
    try:
        return str(w.cget("text"))
    except tk.TclError:
        return ""


root = tk.Tk(); root.withdraw()
a = app.App(root); root.update()
assert [a.nb.tab(t, "text") for t in a.nb.tabs()] == ["Farming", "To do", "Controls"] and a.nb.index("current") == 0
page = a.nb.nametowidget(a.nb.tabs()[2])
heads = [words(w) for w in widgets(page) if str(w.winfo_class()) == "TLabel" and w.cget("style") == "Head.TLabel" and words(w) not in "▼▶"]
assert heads == ["General", "Shooting stars", "Rainbow bombing", "Chores", "Alerts"], heads
assert a.s["collapsed"] == ["stars", "alerts"]                 # the alerts start folded, the rest as it was
text = " ".join(words(w) for w in widgets(page))
for gone in ("Dry run", "Star farming", "Farm Contracts", "bombed floor clears", "Drone toggle"):
    assert gone not in text, gone

keep = json.loads(json.dumps(a.s))
for f in (a.opts_changed, a.bomber_changed, a.chores_changed, a.notify_changed):
    f(); assert a.s == keep, f                                   # nothing changes by itself
SWITCH = {"Keep the game open": "keep_game_open", "Close a menu": "idle_return_on", "Start OBS": "obs_autostart", "Tap shooting": "stars_on",
          "Bomb rainbow": "bomber_on", "Transmuter": "bomb_seq", "Bomb of Plenty": "bomb_seq", "Infinity": "bomb_seq", "Only while": "bomb_by_drones",
          "Loot lootbugs": "lootbug_on", "and Buy All": "lootbug_buy", "Claim the": "freebie_on", "Fire all": "barrage_on", "Collect the": "gifts_on", "Export the": "stats_export_on",
          "Sound:": "rainbow_ping", **{"Windows notification: " + t: "notify" for _, t in notify.KINDS}}
ticks = [w for w in widgets(page) if w.winfo_class() == "TCheckbutton"]
assert len(ticks) == len(SWITCH), [words(w) for w in ticks]
for w in ticks:
    key = [k for t, k in SWITCH.items() if words(w).startswith(t)]
    assert len(key) == 1, words(w)
    w.invoke(); changed = [k for k in a.s if a.s[k] != keep.get(k)]
    assert changed == key, (words(w), changed)
    w.invoke(); assert a.s == keep, words(w)                     # and back
for var, change, key, typed, want in ((a.v_every, a.chores_changed, "freebie_every_min", "3", 10), (a.v_barr_every, a.chores_changed, "barrage_every_min", "x", 45),
                                      (a.v_fu_s, a.bomber_changed, "bomb_followup_s", "99", 60.0), (a.v_b_inf_n, a.bomber_changed, "bomb_inf_n", "7", 7)):
    var.set(typed); change(); assert a.s[key] == want, key
for ev in (("drone_btn", "green"), ("star", 5), ("lootbug",), ("rainbow",)):
    a.engine.emit(*ev)
a.poll()
assert "green" in words(a.toggle_lbl) and "5 caught" in words(a.stars_lbl) and "lootbugs looted: 1" in words(a.chore_lbl)
root.destroy()
print("the Controls tab: all right")
