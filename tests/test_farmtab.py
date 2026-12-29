"""The Farming tab, with a pretend mouse, off the screen. Touches neither the real game nor data/.
python tests/test_farmtab.py [picture.png]"""
import os, random, sys, time, tkinter as tk
from tkinter import ttk
from types import SimpleNamespace as NS
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
picture = sys.argv[1] if len(sys.argv) > 1 else None
sys.path[:0] = [HERE, os.path.join(HERE, "tests")]
from test_farming import Pretend, T, farm, run      # noqa: E402
import farmtab, phone_list, tasklist      # noqa: E402

g = Pretend(); g.v.update(Scorpio=1101.0, Virgo=5.0); g.rate.update(Gemini=.05, Scorpio=.02, Virgo=0); g.stars = {"Gemini": 60, "Scorpio": 40}; g.needs_floor.update(Scorpio=40)
f = farm([T("vein", 15000, "Valley Veins", bombing="auto", bomb="veinmorpher", count="more"), T("star", 20000, "Gemini"), T("star", 8000, "Scorpio", None, "auto", "veinmorpher"),
          T("vein", 200000, "Beach Veins", 50), T("ore", 9e9, "Lapis", 43), T("star", 500, "Capricorn", count="more")])
f.leave("done"); run(f, g, 1500); f.make_current(3); run(f, g, 900); f.make_current(2); run(f, g, 60)
f.log = lambda s: said.append(s); said = []

root = tk.Tk(); root.geometry("660x620+60+40" if picture else "660x620-4000+40"); root.lower()      # (off the screen nothing is painted)
root.configure(bg="#1e1f24")
st = ttk.Style(root); st.theme_use("clam")
st.configure(".", background="#1e1f24", foreground="#e8e8ea", fieldbackground="#2a2c33", font=("Segoe UI", 10)); st.configure("Card.TFrame", background="#2a2c33")
errors = []; root.report_callback_exception = lambda *a: errors.append(a)
nb = ttk.Notebook(root); nb.pack(fill="both", expand=True)
tab = farmtab.FarmTab(NS(engine=NS(farm=f, running=True)), nb, ("#2a2c33", "#e8e8ea", "#9a9ca5", "#ffb35c"))
farmtab.FarmTab.EVERY = .05
L, c = tab.list, tab.list.c


def settle(orders=True):
    """Let the window and the helper's thread (here: do_orders) work until both are done, and the window has looked again."""
    end = time.time() + .3
    while time.time() < end or orders and tab.waiting:
        root.update()
        if orders:
            f.do_orders()
        time.sleep(.01)
    assert not errors, errors


name = lambda t: t["title"].split(":")[0].split()[0]      # noqa: E731
def seen(): over, cur, nxt = tasklist.split(L.f); return [name(t) for t in over], cur and name(cur), [name(t) for t in nxt]      # noqa: E302, E704
def true(): over, cur, nxt = tasklist.split(f.summary()); return [name(t) for t in over], cur and name(cur), [name(t) for t in nxt]      # noqa: E302, E704
def row(n): return next(r for r in L.rows if r[2] == next(t["id"] for t in L.f["tasks"] if name(t) == n))      # noqa: E302, E704
def scr(y): return int(y - c.canvasy(0))      # noqa: E302, E704
def mid(n): r = row(n); return scr((r[0] + r[1]) / 2)      # noqa: E302, E704


def drag(x, y, x2, y2, up=True):
    c.event_generate("<ButtonPress-1>", x=x, y=int(y))
    for i in range(1, 9):
        c.event_generate("<B1-Motion>", x=int(x + (x2 - x) * i / 8), y=int(y + (y2 - y) * i / 8))
    if up:
        c.event_generate("<ButtonRelease-1>", x=int(x2), y=int(y2))


def click(text):
    """One of the buttons drawn in the list."""
    i = next(i for i in c.find_all() if c.type(i) == "text" and c.itemcget(i, "text") == text)
    x, y = c.coords(i); c.event_generate("<ButtonPress-1>", x=int(x) + 3, y=scr(y) + 3); c.event_generate("<ButtonRelease-1>", x=int(x) + 3, y=scr(y) + 3)


def ok(want):
    assert seen() == want, seen()                    # at once
    settle(); assert seen() == true() == want, (seen(), true())


settle(); assert seen() == (["Valley"], "Gemini", ["Beach", "Scorpio", "Lapis", "Capricorn"]), seen()
texts = " | ".join(c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text")
assert "Farmed for 25 min so far" in texts and "at its last pace" in texts and "Finished (1)" in texts, texts
if picture:
    from PIL import Image
    import ctypes
    def shoot(path, w=None):      # noqa: E306
        w = w or root; w.lower(); root.update(); time.sleep(.2); root.update()
        u, gd = ctypes.windll.user32, ctypes.windll.gdi32; h = u.GetAncestor(w.winfo_id(), 2); W, H = w.winfo_width() + 20, w.winfo_height() + 40
        dc = u.GetWindowDC(h); m = gd.CreateCompatibleDC(dc); b = gd.CreateCompatibleBitmap(dc, W, H); gd.SelectObject(m, b); u.PrintWindow(h, m, 2)
        buf = ctypes.create_string_buffer(W * H * 4); gd.GetBitmapBits(b, len(buf), buf); Image.frombuffer("RGB", (W, H), buf, "raw", "BGRX", 0, 1).save(path)
    shoot(picture)

# into the slot, out of it, and around
drag(100, mid("Lapis"), 120, 30); ok((["Valley"], "Lapis", ["Gemini", "Beach", "Scorpio", "Capricorn"]))
drag(100, mid("Lapis"), 100, mid("Scorpio") + 12); ok((["Valley"], "Gemini", ["Beach", "Lapis", "Scorpio", "Capricorn"]))
drag(100, mid("Beach"), 100, scr(row("Scorpio")[1]) - 3); ok((["Valley"], "Gemini", ["Lapis", "Scorpio", "Beach", "Capricorn"]))
drag(100, mid("Beach"), 100, mid("Beach") + 8); ok((["Valley"], "Gemini", ["Lapis", "Scorpio", "Beach", "Capricorn"]))
assert sum("in the window" in s for s in said) == 3, said
drag(100, 40, 100, scr(L.top) + 4); ok((["Valley"], "Lapis", ["Gemini", "Scorpio", "Beach", "Capricorn"]))      # just below the slot: next
drag(100, 40, 100, scr(L.top) + 4); ok((["Valley"], "Gemini", ["Lapis", "Scorpio", "Beach", "Capricorn"]))
# held: nothing is redrawn away, whatever the helper says meanwhile; Escape puts it back
drag(100, mid("Beach"), 100, mid("Lapis") + 5, up=False); f.set_repeat(True); settle(); assert c.find_withtag("ghost") and tab.v_rep.get()
if picture:
    shoot(picture.replace(".png", "_drag.png"))
c.event_generate("<Escape>"); c.focus_force(); L.escape(); ok((["Valley"], "Gemini", ["Lapis", "Scorpio", "Beach", "Capricorn"])); f.set_repeat(False)
# to the left: Delete
drag(300, mid("Lapis"), 285, mid("Lapis")); assert L.swiped is None
drag(300, mid("Lapis"), 180, mid("Lapis")); assert L.swiped is not None
if picture:
    shoot(picture.replace(".png", "_delete.png"))
c.event_generate("<ButtonPress-1>", x=100, y=mid("Beach")); c.event_generate("<ButtonRelease-1>", x=100, y=mid("Beach")); assert L.swiped is None and L.open is None and len(f.tasks) == 6
drag(300, mid("Lapis"), 180, mid("Lapis")); c.event_generate("<ButtonPress-1>", x=c.winfo_width() - 20, y=mid("Lapis")); ok((["Valley"], "Gemini", ["Scorpio", "Beach", "Capricorn"]))
# clicks: a task's buttons
c.event_generate("<ButtonPress-1>", x=100, y=mid("Beach")); c.event_generate("<ButtonRelease-1>", x=100, y=mid("Beach"))
if picture:
    shoot(picture.replace(".png", "_open.png"))
click("Move up"); ok((["Valley"], "Gemini", ["Beach", "Scorpio", "Capricorn"]))
L.open = row("Beach")[2]; L.draw(); click("Move down"); ok((["Valley"], "Gemini", ["Scorpio", "Beach", "Capricorn"]))
L.open = row("Beach")[2]; L.draw(); click("Farm this now"); ok((["Valley"], "Beach", ["Gemini", "Scorpio", "Capricorn"]))
click("Skip this task"); ok((["Valley"], "Gemini", ["Beach", "Scorpio", "Capricorn"]))
tab.v_skip.set(True); tab.send({"do": "skip_to", "to": "bottom"}); settle(); assert f.skip_to == "bottom"
click("Skip this task"); ok((["Valley"], "Beach", ["Scorpio", "Capricorn", "Gemini"]))
click("▸  Finished (1)"); L.c.yview_moveto(1); root.update(); drag(100, mid("Valley"), 100, mid("Capricorn") + 2); ok(([], "Beach", ["Scorpio", "Capricorn", "Valley", "Gemini"])); c.yview_moveto(0)
L.open = row("Valley")[2]; L.draw(); click("Delete"); assert len(L.f["tasks"]) == 5; click("Sure? Click again"); ok(([], "Beach", ["Scorpio", "Capricorn", "Gemini"]))
L.open = row("Capricorn")[2]; L.delete_key(); ok(([], "Beach", ["Scorpio", "Gemini"]))
# refused: back to what the helper has, and why
f.orders.put(("remove", (index := 1,))); drag(100, mid("Scorpio"), 100, 30); assert seen()[1] == "Scorpio"; settle(); assert seen() == true() == ([], "Beach", ["Gemini"]) and tab.said.cget("text") == phone_list.CHANGED
# a busy helper: several changes, in order, nothing jumps back meanwhile
drag(100, mid("Gemini"), 100, 30); drag(100, mid("Beach"), 100, 30); drag(100, mid("Beach"), 100, scr(row("Gemini")[1]) + 5); was = seen(); settle(False); assert seen() == was == ([], "Gemini", ["Beach"]) and tab.waiting == 3
settle(); assert seen() == true() == was
# the form
tab.open_form(None); d = tab.dialog; d.v["kind"].set("Star"); d.kind_changed(); d.v["item"].set("Leo"); d.ok(); assert d.err.cget("text") and not d.sent
d.v["goal"].set("1.5k"); d.v["where"].set("As the current task"); d.ok(); settle(); assert tab.dialog is None and true()[1:] == ("Leo", ["Gemini", "Beach"]) and f.task()["goal"] == 1500, true()
f.tasks[1]["goal"] = 123456789; settle(); tab.open_form(f.ids[1]); d = tab.dialog; root.update()
if picture:
    shoot(picture.replace(".png", "_form.png"), d.top)
d.v["bombs"].set(farmtab.RAINBOW); d.ok(); settle(); assert f.tasks[1]["goal"] == 123456789 and f.tasks[1]["bombing"] == "rainbow"      # the exact goal stays
tab.open_form(f.ids[1]); d = tab.dialog; f.tasks[1]["goal"] -= 100; settle(); settle(); d.v["goal"].set("5000"); d.ok(); assert "in the meantime" in d.err.cget("text"); d.ok(); settle(); assert f.tasks[1]["goal"] == 5000
# to nothing, and on from there
for _ in range(3):
    L.remove(L.f["tasks"][0]["id"]); settle()
assert seen() == ([], None, []) and not f.on and not tab.v_on.get()
tab.v_on.set(True); tab.send({"do": "switch", "on": True}); settle(); assert tab.said.cget("text") == "Add a task first." and not tab.v_on.get()

# what's shown at once is what the helper then does: thousands of random moves
rnd = random.Random(2)
for _ in range(400):
    n = rnd.randrange(1, 7); h = farm([T("star", 100 + i, s) for i, s in enumerate(("Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo")[:n])])
    for _ in range(rnd.randrange(n)):
        h.leave("done")
    h.set_skip_to(rnd.choice(["next", "bottom"])); h.on = h.on and rnd.random() < .8
    for _ in range(8):
        s = h.summary(); over, cur, nxt = tasklist.split(s)
        if not s["tasks"]:
            break
        i, what = rnd.choice(s["tasks"])["id"], rnd.choice(["put", "put", "put", "skip", "remove"])
        if what == "skip" and s["can_skip"] and nxt:
            want, d = tasklist.skipped(s), {"do": "skip", "id": cur["id"]}
        elif what == "remove":
            want, d = tasklist.without(s, i), {"do": "remove", "id": i}
        else:
            to = rnd.choice([tasklist.SLOT, None, *(t["id"] for t in nxt if t["id"] != i)])
            if to == tasklist.SLOT and cur and cur["id"] == i:
                continue
            want, d = tasklist.moved(s, i, to), {"do": "current", "id": i} if to == tasklist.SLOT else {"do": "place", "id": i, "before": to}
        phone_list.apply(h, d); s = h.summary()
        assert [[t["id"] for t in s["tasks"]], s["at"], s["on"], s["can_skip"], bool(s["finished"] and not s["on"])] == \
            [[t["id"] for t in want["tasks"]], want["at"], want["on"], want["can_skip"], bool(want["finished"] and not want["on"])], (d, s, want)
root.destroy()
print("the Farming tab: all right")
