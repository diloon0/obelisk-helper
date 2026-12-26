"""Augury's sender against the helper's reader: the same choices, and everything the window can make is accepted. Sends nothing."""
import importlib.util, itertools, json, os, subprocess, sys, tkinter as tk
from importlib.machinery import SourceFileLoader
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv, SHOW = [sys.argv[0], "--no-lock"], sys.argv[1:]
sys.path[:0] = [HERE]
import farming, inbox, readers      # noqa: E402
sys.dont_write_bytecode = True
loader = SourceFileLoader("sender", os.path.join(HERE, "augury", "Obelisk Farm Sender.pyw"))
S = importlib.util.module_from_spec(importlib.util.spec_from_loader("sender", loader))
loader.exec_module(S)

assert S.KINDS == farming.KINDS and S.BOMBS == readers.BOMB_NAMES and S.LAST_FLOOR == readers.LAST[2] and S.MAX_TASKS == inbox.MAX_TASKS
for k in S.KINDS:
    assert S.ITEMS.get(k, []) == farming.items(k), k
    assert tuple(c for c, _ in S.COUNTS.get(k, S.COUNTS_ELSE)) == inbox.COUNTS.get(k, inbox.COUNTS_ELSE), k
assert tuple(k for k, _ in S.PLACES) == inbox.WHERE
for i, (a, b) in S.FLOORS.items():
    assert (readers.FLOORS[i][0], readers.FLOORS[i][-1]) == (a, b), i
for x in ("200m", "1,500", "1.5b", " 3 ", "0", "-4", "", "x", "nan", "inf", "1e30", "2t"):
    assert S.number(x) == farming.parse(x), x

root = tk.Tk()
root.withdraw()
w = S.Window(root)
made = 0
for kind, name in S.KINDS.items():                      # every kind, item, way of counting; every bomb choice in turn
    w.v["kind"].set(name)
    w.kind_changed()
    bombs = itertools.cycle(S.BOMB_CHOICES)
    for item, (count, text) in itertools.product(S.ITEMS.get(kind) or [""], w.counts()):
        for floor in ("", "54") if kind not in farming.OWN_FLOOR else ("",):
            for k, v in (("item", item), ("count", text), ("goal", "56" if kind == "climb" else "2.5k"), ("floor", floor), ("bombs", next(bombs))):
                w.v[k].set(v)
            w.tasks = []
            w.add()
            d, why = w.message()
            got = inbox.parse(json.dumps(d).encode())
            assert not why and got["tasks"] == w.tasks and got["tasks"][0]["count"] == count and S.title(w.tasks[0]), (d, got)
            made += 1
w.v["kind"].set("Climb to floor"); w.kind_changed(); w.v["goal"].set("63"); w.tasks = []; w.add(); assert not w.tasks
w.v["goal"].set("lots"); w.tasks = []; w.add(); assert not w.tasks
w.v["goal"].set("5"); w.v["kind"].set("Ore"); w.kind_changed(); w.v["floor"].set("99"); w.add(); assert not w.tasks
assert w.message()[0] is None                            # nothing to send
w.v["floor"].set(""); w.add()
first = w.message()[0]
assert w.message()[0]["id"] == first["id"]               # a second try is the same message
w.v["where"].set(S.PLACES[2][1]); w.v["on"].set("Turn on"); w.v["repeat"].set("Turn off")
d = w.message()[0]
assert d["id"] != first["id"] and (d["where"], d["on"], d["repeat"]) == ("replace", True, False) and inbox.parse(json.dumps(d).encode())
w.sent("No luck."); assert w.tasks and w.message()[0]["id"] == d["id"]
w.sent(None); assert not w.tasks and w.v["on"].get() == S.KEEP
w.v["repeat"].set("Turn on"); assert inbox.parse(json.dumps(w.message()[0]).encode())["repeat"] is True       # no tasks, only a switch

calls = []                                               # what Tailscale is asked to do, and what its answers become


def pretend(code, err=""):
    def run(cmd, **k):
        calls.append((cmd, json.load(open(cmd[-2], encoding="utf-8"))))
        return subprocess.CompletedProcess(cmd, code, "", err)
    return run


S.tailscale = lambda: "tailscale.exe"
real, S.subprocess.run = subprocess.run, pretend(0)
assert S.send(d) is None and calls[0][1] == d and calls[0][0][-1] == S.DESKTOP + ":"
import fnmatch      # noqa: E402
assert fnmatch.fnmatch(os.path.basename(calls[0][0][-2]), inbox.PATTERN) and not os.path.exists(calls[0][0][-2])
S.subprocess.run = pretend(1, "warning\nno such host")
assert "no such host" in S.send(d)


def slow(cmd, **k):
    raise subprocess.TimeoutExpired(cmd, 1)


S.subprocess.run = slow
assert "didn't answer" in S.send(d)
S.tailscale = lambda: None
assert "isn't installed" in S.send(d)
S.subprocess.run = real
print(f"the sender: all right ({made} different tasks made in its window, all accepted by the helper)")
if SHOW:                                                 # a picture of the window, filled in
    from PIL import ImageGrab
    for kind, item, goal, bomb in (("Vein", "Beach Veins", "500", "Autobomb: Veinmorpher"), ("Star", "Aries", "3", "Autobomb: Exp Bomb"), ("Contracts", "", "2", S.RAINBOW)):
        w.v["kind"].set(kind); w.kind_changed(); w.v["item"].set(item); w.v["goal"].set(goal); w.v["bombs"].set(bomb); w.add()
    root.geometry("+40+40"); root.deiconify(); root.update(); root.after(400, root.quit); root.mainloop()
    ImageGrab.grab(window=root.winfo_id()).save(SHOW[0])
root.destroy()
