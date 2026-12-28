"""The waiting program (closed with the pink button): when it opens the helper again, what the phone sees, what's sent.
Pretend computer, pretend Apple, a scratch folder. python tests/test_waiting.py"""
import ctypes, os, subprocess, sys, tempfile, time
import tkinter as tk
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], "--no-lock"]
sys.path.insert(0, HERE)
import phone, waiting      # noqa: E402

# ---- is the computer in use?
q, pads, full = [0.0], [((0, 5),)], [False]
T = 1_000_000.0
us = waiting.Usage(T, lambda: q[0], lambda: pads[0], lambda: full[0])
for i in range(100):
    q[0] = float(i)
    us.step(T + i)
assert us.last == T, us.last - T                                  # nothing since the start
pads[0] = ((0, 6),)
assert us.step(T + 100) == T + 100                                # a controller was touched
q[0] = 101.0
assert us.step(T + 101) == T + 100
full[0] = True
assert us.step(T + 102) == T + 102                                # a game or a film fills the screen
full[0], q[0] = False, 3.0
assert us.step(T + 110) == T + 107                                # the mouse
assert us.step(T + 5000) == T + 5000                              # it was asleep: count from now
assert waiting.quiet_for() >= 0 and isinstance(waiting.pads(), tuple) and waiting.full_screen() in (True, False)      # the real ones answer

# ---- when it opens
P = lambda: waiting.Plan(T, 7200, 120)      # noqa: E731
p = P()
assert [p.step(T + s, T, False) for s in (1, 7199, 7200, 7201, 7319, 7320, 7321)] == [None, None, "count", None, None, "open", None]
assert p.step(T + 7340, T, True) is None                          # it's already opening
assert p.step(T + 7420, T, False) is None and p.step(T + 7420 + 7200, T, False) == "count"      # it didn't open: later again
p = P()
assert p.step(T + 7200, T, False) == "count" and p.step(T + 7250, T + 7250, False) == "stop"    # somebody came back
assert p.step(T + 7330, T + 7250, False) is None and p.step(T + 14449, T + 7250, False) is None
assert p.step(T + 14450, T + 7250, False) == "count"
p.not_now(T + 14460)
assert p.step(T + 14580, T + 14460, False) is None and p.step(T + 21660, T + 14460, False) == "count"
p = P()
assert p.step(T + 5, T + 5, True) == "open"                       # the phone doesn't wait
assert all(P().step(T + s, T + s - 60, False) is None for s in range(0, 50000, 50))        # in use all day

# ---- the one notification
m = waiting.message
assert m({"save": "done", "auto": True, "gone": True}) == ("Kaitlin closed the helper and the game", "The save was uploaded to the cloud first.")
assert "half an hour" in m({"save": "unread", "auto": True})[1] and "auto-save is off" in m({"save": "late", "auto": False})[1]
assert "didn't close" in m({"save": "done", "gone": False})[1] and "couldn't" in m({})[1]

# ---- the phone, and the countdown window
lock, sent = [False], []
ph = phone.Phone(tempfile.mkdtemp(), lambda t: None, locked=lambda t: lock[0], send=lambda *a: sent.append(a) or 201)
now = time.time()
assert ph.status(now) == {"starting": True} and ph.order("/open", {}, now) == (200, {"ok": True}) and not ph.open_asked      # not closed
root = tk.Tk(); root.withdraw()
opened, here, used = [], [False], [now]
use = type("U", (), {"step": lambda self, t: used[0]})()
waiting.log = lambda t: None
w = waiting.Waiting(root, ph, {"t": now - 60}, lambda: opened.append(1), use, waiting.Plan(now, 7200, 120), lambda: here[0])
w.step()
s = ph.status(now)
assert s["closed"] == {"since": now - 60, "used": now, "opening": False} and set(s) == {"closed", "now", "page"}, s
for path in ("/list", "/todo", "/control", "/resources"):
    assert ph.order(path, {}, now)[1] == {"error": "The helper is closed."}
lock[0] = True                                                    # lockdown: nothing at all, and nothing is done
assert ph.status(now) == {"lockdown": True} and ph.order("/open", {}, now) == (200, {"lockdown": True})
w.step(); assert not opened
lock[0] = False
assert ph.order("/open", {}, now) == (200, {"ok": True})
w.step(); assert opened == [1] and ph.status(now)["closed"]["opening"]
w.step(); assert opened == [1]                                    # once
w.plan = waiting.Plan(now - 7300, 7200, 120); used[0] = now - 7300
w.step(); root.update()
assert w.win and "seconds" in w.left.cget("text")
no = [b for b in w.win.winfo_children() if b.winfo_class() == "Button"]
assert [b.cget("text") for b in no] == ["Not now"]
no[0].invoke(); assert w.win is None and w.plan.until is None
w.step(); assert w.win is None and opened == [1]
w.plan = waiting.Plan(now - 7300, 7200, 120)
w.step(); assert w.win
w.plan.until = time.time() - 1
w.step(); assert opened == [1, 1] and w.win is None               # nobody there: it opens
here[0] = True
w.step(); assert w.done                                           # the helper is open: the program ends
root.destroy()

# ---- it knows whether the helper runs by its mutex
name = f"Local\\ObeliskTest{os.getpid()}"
assert not waiting.running(name)
h = waiting.k32.CreateMutexW(None, False, name)
assert waiting.running(name)
waiting.k32.CloseHandle(ctypes.c_void_p(h)); assert not waiting.running(name)
print("waiting: all fine")
