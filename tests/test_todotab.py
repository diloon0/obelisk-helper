"""The To do tab, with a pretend mouse, off the screen. Touches neither the real game nor data/.
python tests/test_todotab.py [picture.png]"""
import os, sys, tempfile, time, tkinter as tk
from tkinter import ttk
from types import SimpleNamespace as NS
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
picture = sys.argv[1] if len(sys.argv) > 1 else None
sys.argv = [sys.argv[0], "--no-lock"]
sys.path.insert(0, HERE)
import farming, todo, todotab      # noqa: E402
TMP = tempfile.mkdtemp()
farming.FILE = todo.FILE = os.path.join(TMP, "never.json")

logs = []
f = farming.Farm(logs.append, path=os.path.join(TMP, "farm.json")); td = todo.Todo(logs.append, os.path.join(TMP, "todo.json"))
f.set_tasks([{"kind": "star", "item": "Gemini", "goal": 16589, "count": "total", "floor": None, "bombing": "none", "bomb": None}])
td.cards = {"Aries": {"level": 12, "most": 20, "price": 1746}, "Gemini": {"level": 16, "most": 20, "price": 4263}, "Capricorn": {"level": 2, "most": 20, "price": 375},
            "Leo": {"level": 3, "most": 3, "price": None}, "Star Spawn Rate": {"level": 16, "most": 20, "price": 230926}, "Libra": {"level": 2, "most": 20, "price": 375}}
td.counts, td.read_t = {"Gemini": 212, "Capricorn": 107, "Aries": 287, "Atomic Veins": 160362, "Libra": 900, "Space Veins": 62875}, time.time() - 420
td.items = [{"id": 2, "name": "Gemini", "to": 17, "buy": True}, {"id": 4, "name": "Capricorn", "to": 6, "buy": True}, {"id": 3, "name": "Libra", "to": 4, "buy": True},
            {"id": 5, "name": "Star Spawn Rate", "to": 17, "buy": False}, {"id": 6, "title": "Drill power 12", "menu": "Workshop", "costs": {"Space Veins": 90000}}, {"id": 7, "note": "ask about the pet"}]

root = tk.Tk(); root.geometry("660x680+60+40" if picture else "660x680-4000+40"); root.lower()      # (off the screen nothing is painted)
root.configure(bg="#1e1f24")
st = ttk.Style(root); st.theme_use("clam")
st.configure(".", background="#1e1f24", foreground="#e8e8ea", fieldbackground="#2a2c33", font=("Segoe UI", 10)); st.configure("Card.TFrame", background="#2a2c33")
errors = []; root.report_callback_exception = lambda *a: errors.append(a)
nb = ttk.Notebook(root); nb.pack(fill="both", expand=True)
tab = todotab.TodoTab(NS(engine=NS(farm=f, todo=td, running=True)), nb, ("#2a2c33", "#e8e8ea", "#9a9ca5", "#ffb35c"))
todotab.TodoTab.EVERY = .05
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


def texts(): return [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]      # noqa: E704
def names(): return [i.get("name") or i.get("title") or i["note"] for i in L.f["items"]]      # noqa: E302, E704
def true(): return [i.get("name") or i.get("title") or i["note"] for i in td.items]      # noqa: E302, E704


def click(text, n=0):
    i = [i for i in c.find_all() if c.type(i) == "text" and c.itemcget(i, "text") == text][n]
    b = c.bbox(i); x, y = (b[0] + b[2]) // 2, (b[1] + b[3]) // 2
    c.yview_moveto(0); c.yview_scroll(int(max(0, y - 100)), "units")
    c.event_generate("<ButtonPress-1>", x=int(x), y=int(y - c.canvasy(0)))


# --- what it shows
settle(); T = texts()
for s in ("Gemini to level 17", "now 16, the helper buys it", "4,263 Gemini stars: 4,051 to go", "230,926 Atomic Veins: 70,564 to go", "now 16, you buy it", "844 Libra stars: ✓ you have enough", "Drill power 12", "Workshop",
          "ask about the pet", "buying soon", "▾  Stars", "▸  Star upgrades", "✓ full"):
    assert s in T, (s, T)
assert tab.when.cget("text") == "Read 7 min ago." and "Star Spawn Rate" not in T and "To do, the most important first" in T
click("▸  Star upgrades"); assert "Star Spawn Rate" in texts()

# --- levels: shown at once, two quick clicks count twice, and the farming goal follows
click("Gemini to level 17"); T = texts(); assert "to level 17 of 20" in T and "Farm it next" in T and "Move up" not in T and "Move down" in T
click(" − "); assert tab.waiting == 0                                            # not below the next level
click(" + "); click(" + "); assert "to level 19 of 20" in texts() and td.items[0]["to"] == 17
settle(); two = td.costs(td.items[0])["Gemini"]; assert td.items[0]["to"] == 19 and f.tasks[0]["goal"] == two and tab.said.cget("text") == f"Gemini: to level 19. Farming goal: {two:,} Gemini stars."
assert any("To do: in the window: changed" in x for x in logs), logs
click(" − "); click(" − "); settle(); assert td.items[0]["to"] == 17 and f.tasks[0]["goal"] == 4263
click("☑  Buy it for me"); assert "☐  Buy it for me" in texts(); settle(); assert td.items[0]["buy"] is False and "now 16, you buy it" in texts()
click("☐  Buy it for me"); settle(); assert td.items[0]["buy"] is True

# --- the order
click("Move down"); assert names()[:2] == ["Capricorn", "Gemini"] and true()[0] == "Gemini"; settle(); assert true() == names() and true()[1] == "Gemini"
click("Move down"); click("Move to the top"); settle(); assert true() == names() and true()[0] == "Gemini"
# --- farm it
click("Capricorn to level 6"); click("Farm it next"); settle(); assert [(t["item"], t["goal"]) for t in f.tasks] == [("Gemini", 4263), ("Capricorn", 2162)] and "added" in tab.said.cget("text")
# --- add and remove; a second click is needed
click("Add"); settle(); assert true()[-1] == "Aries" and "Aries to level 13" in texts()
n = texts().count(" +1 "); click(" +1 "); settle(); assert td.items[-1]["to"] == 14 and n == 5, n
click("Aries to level 14"); click("Remove"); assert true()[-1] == "Aries" and "Sure? Click again" in texts(); click("Sure? Click again"); assert "Aries" not in names(); settle(); assert "Aries" not in true()
# --- every button is inside the window, however narrow
for w in (660, 480):
    root.geometry(f"{w}x680"); settle()
    for i in [i["id"] for i in L.f["items"]]:
        L.pick(i); assert all(h[2] <= c.winfo_width() for h in L.hot), (w, i)
root.geometry("660x680"); settle(); L.pick(None)
# --- refused: it says why, and shows what's true again
td.cards["Capricorn"]["level"] = 6; click("Capricorn to level 6")
L.level(next(i for i in L.f["items"] if i["name"] == "Capricorn"), 0); settle(); assert "level 6" in tab.said.cget("text") and tab.said.cget("fg") == "#ffb35c", tab.said.cget("text")
assert "✓ done" in texts()
# --- notes, reading, and buying that's stopped
tab.note.set("  buy   socks "); tab.add_note(); settle(); assert td.items[-1]["note"] == "buy socks" and tab.note.get() == ""
tab.add_note(); settle(); assert tab.said.cget("text") == "Write something first."
tab.read.invoke(); settle(); assert td.asked and tab.read.instate(["disabled"]) and "as soon as" in tab.when.cget("text")
td.asked, td.error = 0.0, "The game is in use right now."; settle(); assert tab.when.cget("text") == td.error and not tab.read.instate(["disabled"]); td.error = ""
td.halt, td.strange = "The price was another one.", 2; settle(); assert any("Buying is stopped. The price" in t for t in texts()) and any("2 new upgrades" in t for t in texts())
click("I've looked: go on buying"); settle(); assert not td.halt; td.asked, td.read_t, td.strange = 0.0, time.time(), 0
# --- an upgrade from another menu
tab.open_form(None); F = tab.dialog; F.ok(); settle(); assert F.err.cget("text") == "Give it a name first." and tab.dialog is F
F.v["title"].set("Pet slot"); F.v["menu"].set("Pets"); F.rows[0][0].set("1.5k"); F.cost_row(); F.rows[1][0].set("200m"); F.rows[1][1].set("Gold"); F.ok(); settle()
assert tab.dialog is None and td.items[-1]["costs"] == {"Space Veins": 1500, "Gold": 200000000} and td.items[-1]["menu"] == "Pets"
click("Pet slot"); click("Change"); F = tab.dialog; assert [(n.get(), o.get()) for n, o in F.rows] == [("1500", "Space Veins"), ("200000000", "Gold")]
F.rows[1][0].set(""); F.v["title"].set("Pet slot 2"); F.ok(); settle(); assert td.items[-1]["title"] == "Pet slot 2" and td.items[-1]["costs"] == {"Space Veins": 1500} and tab.dialog is None
# --- something breaks: it's told, and the tab goes on
real = td.apply; td.apply = lambda *a: 1 / 0; tab.send({"do": "read"}); settle(); assert "didn't work" in tab.said.cget("text") and "ZeroDivisionError" in logs[-1]; td.apply = real
# --- while another tab is in front it asks for nothing
other = ttk.Frame(nb); nb.add(other, text="x"); nb.select(other); settle(); was = tab.next; settle(); assert tab.next == was
nb.select(tab.f); settle(); assert tab.next > was
t0 = time.perf_counter()
for _ in range(100):
    td.view()
print(f"the To do tab: all right ({(time.perf_counter() - t0) * 10:.2f} ms per look)")
if picture:
    from PIL import ImageGrab
    td.items = [i for i in td.items if i.get("title") != "Pet slot 2" and i.get("note") != "buy socks"]; td.cards["Capricorn"]["level"] = 2
    tab.say(""); L.shown = {"Stars"}; settle(); L.pick(td.items[0]["id"]); c.yview_moveto(0)
    root.lift(); root.attributes("-topmost", True); settle(); ImageGrab.grab((root.winfo_rootx(), root.winfo_rooty(), root.winfo_rootx() + root.winfo_width(), root.winfo_rooty() + root.winfo_height())).save(picture)
