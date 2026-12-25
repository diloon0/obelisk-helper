"""The Controls tab on the phone: every setting on the list changes only itself, everything else is refused, and a real
window does it on its own thread. Needs no game; the settings go to a scratch file."""
import json, os, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], "--no-lock"]
sys.path[:0] = [HERE]
import app, farming, phone, phone_controls as pc      # noqa: E402
TMP = tempfile.mkdtemp()
farming.FILE = os.path.join(TMP, "farm_tasks.json")
app.SETTINGS = os.path.join(TMP, "settings.json")
saved, app.save_settings = [], lambda s: saved.append(json.loads(json.dumps(s)))
app.TESTING = True
app.Engine.start = lambda self: None                  # no game, no server
import tkinter as tk      # noqa: E402
root = tk.Tk(); root.withdraw()
a = app.App(root)
lock = [False]
ph = a.engine.phone
ph.locked = lambda t: lock[0]
logs = []
a.log = lambda m, *x: logs.append(m)


def ask(d, path="/control"):
    """As the phone does it: from another thread, while the window goes on."""
    out = []
    t = threading.Thread(target=lambda: out.append(ph.order(path, d, time.time())))
    t.start()
    end = time.time() + 10
    while t.is_alive() and time.time() < end:
        root.update()
        time.sleep(.01)
    assert out, "no answer"
    return out[0]


# --- the list itself: nothing about the lock, notifications or the other tab
words = json.dumps(pc.layout()).lower() + " ".join(pc.FIELDS)
assert not any(w in words for w in ("lock", "notif", "obs", "keep_game", "idle_return"))
assert set(pc.values({})) == set(pc.FIELDS) and set(pc.values(a.s)) == set(pc.FIELDS)
for _, _, kind, var, changed, _ in pc.FIELDS.values():
    assert hasattr(a, var) and changed in ("opts_changed", "bomber_changed", "chores_changed")
    assert kind in ("tick", "number", "choice")

# --- every setting, there and back: only that one changes, also in the window
a.v_b_inf.set(True); a.bomber_changed(); a.chores_changed(); a.opts_changed()
for key, (_, label, kind, var, _, x) in pc.FIELDS.items():
    before = pc.values(a.s)
    other = json.loads(json.dumps(a.s))
    new = (not before[key] if kind == "tick" else x[0] + 1 if kind == "number" and before[key] != x[0] + 1 else x[0] if kind == "number"
           else next(k for k, _ in x if k != before[key]))
    for v in (new, before[key]):
        code, r = ask({"do": "set", "key": key, "value": v})
        assert code == 200 and "ok" in r and label in r["ok"], (key, r)
        want = {**before, key: v}
        assert pc.values(a.s) == want == r["controls"]["values"], (key, pc.values(a.s), want)
        assert saved[-1] == a.s
    assert a.s == other, key
    assert logs[-1].startswith("From the phone: ") and phone.EVENTS.search(logs[-1])
for v, want in (("", ""), ("basic_all", "basic_all"), ("purple", "purple")):
    ask({"do": "set", "key": "bomb_followup", "value": v})
    assert a.s["bomb_followup"] == want

# --- refused: nothing changes
before = json.dumps(a.s)
for d in ({}, {"do": "set"}, {"do": "set", "key": "work_lock", "value": False}, {"do": "set", "key": "keep_game_open", "value": False},
          {"do": "set", "key": ["stars_on"], "value": True}, {"do": "set", "key": "stars_on", "value": 1}, {"do": "set", "key": "stars_on"},
          {"do": "set", "key": "freebie_every_min", "value": 9}, {"do": "set", "key": "freebie_every_min", "value": 601},
          {"do": "set", "key": "freebie_every_min", "value": "20"}, {"do": "set", "key": "freebie_every_min", "value": True},
          {"do": "set", "key": "freebie_every_min", "value": 20.5}, {"do": "set", "key": "bomb_followup", "value": "nuke"},
          {"do": "set", "key": "bomb_followup", "value": []}, {"do": ["claim"]}, {"do": "close"}, {"do": "on_close"}):
    code, r = ask(d)
    assert code == 200 and "error" in r and "ok" not in r and "didn't work" not in r["error"], (d, r)
assert json.dumps(a.s) == before

# --- start and pause: the window's button says so too; twice is no toggle
for do, on in (("start", True), ("start", True), ("pause", False), ("pause", False), ("start", True)):
    r = ask({"do": do})[1]
    assert a.engine.running is on and r["controls"]["running"] is on and "ok" in r
    assert ph.next == 0
    assert ("Pause" if on else "Start") in a.start_btn.cget("text")
assert logs[-1] == "Helper started."

# --- "maybe a different save": not from the phone
a.engine.running, a.engine.savecheck.held = False, True
for do in ("start", "claim", "fire"):
    assert "error" in ask({"do": do})[1]
assert a.engine.savecheck.held and not a.engine.running
a.engine.savecheck.held = False

# --- the two buttons are the window's buttons
did = []
a.claim_now, a.barrage_now = (lambda: did.append("claim")), (lambda: did.append("fire"))
assert "ok" in ask({"do": "claim"})[1] and "ok" in ask({"do": "fire"})[1] and did == ["claim", "fire"]

# --- lockdown: refused at the door, and also if it starts while the window is still busy
before = json.dumps(a.s)
lock[0] = True
assert ask({"do": "set", "key": "stars_on", "value": not a.s["stars_on"]}) == (200, {"lockdown": True})
lock[0] = False
real, ph.window = ph.window, lambda job: (lock.__setitem__(0, True), real(job))
r = ask({"do": "set", "key": "stars_on", "value": not a.s["stars_on"]})[1]
assert r.get("lockdown") and "ok" not in r and "controls" not in r, r
lock[0] = False

# --- the window doesn't answer: told so, and it isn't done later either
late = []
ph.window, phone.WINDOW_PATIENCE = late.append, .2
assert "busy" in ask({"do": "set", "key": "stars_on", "value": not a.s["stars_on"]})[1]["error"]
late[0](a)
ph.window = None
assert "starting" in ask({"do": "pause"})[1]["error"]
assert json.dumps(a.s) == before
ph.window = real

# --- an error in one doesn't stop the window
a.opts_changed = lambda: 1 / 0
assert "didn't work" in ask({"do": "set", "key": "stars_on", "value": True})[1]["error"]
assert "ok" in ask({"do": "pause"})[1]
root.destroy()
print("the phone's controls: all right")
