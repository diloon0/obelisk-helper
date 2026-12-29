"""The To do tab: the same to-do list as on the phone (todo.py), with the same buttons. Click an item for its buttons; stars
and upgrades to add are folded below the list. Like the Farming tab it only draws and asks: the list belongs to the helper's thread."""
import time
import tkinter as tk
from tkinter import ttk
import farmtab, farming, todo
from tasklist import ACCENT, Board, GOOD, LINE


def num(n):
    return "?" if n is None else f"{n:,}"


def enough(c):
    return c["have"] is not None and c["have"] >= c["cost"]


class TodoTab(farmtab.Tab):
    NAME = "To do"

    def __init__(self, app, nb, colours):
        super().__init__(app, colours)
        self.todo = app.engine.todo
        card, fg, muted, warn = colours
        self.f = f = ttk.Frame(nb, padding=(0, 8))
        nb.add(f, text="To do")
        top = ttk.Frame(f, style="Card.TFrame", padding=(10, 8))
        top.pack(fill="x")
        self.read = ttk.Button(top, text="Read my levels", width=20, command=lambda: self.send({"do": "read"}))
        self.read.pack(side="left")
        self.when = tk.Label(top, bg=card, fg=muted, font=("Segoe UI", 9), anchor="w", justify="left", wraplength=400)
        self.when.pack(side="left", fill="x", expand=True, padx=10)
        low = ttk.Frame(f, style="Card.TFrame", padding=(10, 8))
        low.pack(side="bottom", fill="x", pady=(8, 0))
        self.said = tk.Label(low, text="", bg=card, fg=muted, font=("Segoe UI", 9), anchor="w", justify="left", wraplength=560)
        self.said.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(low, text="Add an upgrade from another menu", command=lambda: self.open_form(None)).pack(side="left")
        self.note = tk.StringVar(low)
        ttk.Button(low, text="Add note", command=self.add_note).pack(side="right")
        e = ttk.Entry(low, textvariable=self.note)
        e.pack(side="left", fill="x", expand=True, padx=8)
        e.bind("<Return>", lambda e: self.add_note())
        self.list = TodoList(f, colours, self.send, self.open_form)
        self.list.pack(fill="both", expand=True, pady=(8, 0))
        self.show(self.look(self.farm))                          # (the helper's thread hasn't started yet)
        self.refresh()

    # ---------------------------------------------------------------- on the helper's thread
    def look(self, farm):
        return self.todo.view()

    def apply(self, farm, d):
        return self.todo.apply(farm, d, "in the window")

    # ---------------------------------------------------------------- in the window
    def show(self, v):
        ago = time.time() - v["at"]
        self.when.configure(fg=self.colours[3] if v["error"] and not v["asked"] else self.colours[2], text=(
            "The helper reads them as soon as it has a moment." if v["asked"] else v["error"] or (
                f"Read {'just now' if ago < 60 else farming.span(ago) + ' ago'}." if v["at"] else
                "The helper opens the game's Stargazing menu for about 10 seconds to read them.")))
        self.read.configure(state="disabled" if v["asked"] else "normal", text="Reading..." if v["asked"] else "Read my levels again" if v["at"] else "Read my levels")
        self.list.show({k: v[k] for k in ("items", "menus", "halt", "strange")})

    def say(self, text):
        self.said.configure(text=text, fg=self.colours[3])

    def done(self, trouble, said):
        if not trouble:
            self.said.configure(text=said or "", fg=self.colours[2])

    def add_note(self):
        def told(trouble):
            self.say(trouble)
            if not trouble:
                self.note.set("")
        self.send({"do": "add", "note": self.note.get()}, told)

    def open_form(self, i):
        if self.dialog:
            self.dialog.close()
        it = next((x for x in self.list.f["items"] if x["id"] == i), None)
        if i is None or it:
            self.dialog = Form(self, it)


class TodoList(Board):
    """act(d) = do what the phone would ask for (Todo.apply); form(id) = change that upgrade."""

    def __init__(self, parent, colours, act, form):
        super().__init__(parent, colours)
        self.act, self.form, self.shown = act, form, {"Stars"}           # shown: the menus you've unfolded
        for on, do in (("<ButtonPress-1>", self.press), ("<Motion>", self.hover), ("<Escape>", lambda e: self.pick(None)),
                       ("<Up>", lambda e: self.step(-1)), ("<Down>", lambda e: self.step(1))):
            self.c.bind(on, do)

    def show(self, f):
        """f = part of Todo.view()"""
        if f == self.f:
            return
        self.f = f
        if self.open not in [i["id"] for i in f["items"]]:
            self.open = None
        self.draw()

    # ---------------------------------------------------------------- drawing
    def draw(self):
        if not self.f or self.c.winfo_width() < 50:
            return
        c, u, w, f = self.c, self.u, self.c.winfo_width(), self.f
        c.delete("all")
        self.hot, self.rows = [], []
        x, wide, y = 12 * u, w - 24 * u, 8 * u
        if f["halt"]:
            y = self.text(x, y, "⚠ Buying is stopped. " + f["halt"], wide, self.warn, 10, True) + 6 * u
            y = self.button(x, y, "I've looked: go on buying", lambda: self.act({"do": "resume"}))[1] + 12 * u
        y = self.text(x, y, "To do, the most important first", wide, ACCENT, 9, True) + 2 * u
        if not f["items"]:
            y = self.text(x, y + 4 * u, "Nothing yet. Click \"Add\" next to a star or upgrade below.", wide, self.muted, 9) + 6 * u
        for n, i in enumerate(f["items"]):
            if n:
                c.create_line(x, y, w - x, y, fill=LINE, tags="line")
            y = self.item(i, n, y)
        y += 6 * u
        if f["strange"]:
            y = self.text(x, y, (f"There {'is 1 new upgrade' if f['strange'] == 1 else 'are ' + str(f['strange']) + ' new upgrades'} in the game that the helper can't read yet. "
                                 "Ask Claude to teach it, or add it by hand."), wide, self.warn, 9) + 6 * u
        for m in f["menus"]:
            c.create_line(x, y, w - x, y, fill=LINE, tags="line")
            on = m["title"] in self.shown
            y0, y = y, self.text(x, y + 8 * u, f"{'▾' if on else '▸'}  {m['title']}", wide, self.fg, 10, True) + 8 * u
            self.hot.append((0, y0, w, y, lambda t=m["title"]: self.fold(t)))
            for r in m["rows"] if on else ():
                y = self.menu_row(r, y)
        c.tag_raise("line")
        c.configure(scrollregion=(0, 0, w, max(y + 6 * u, c.winfo_height())))

    def item(self, i, n, y):
        """Draw an item at y. -> where it ends"""
        c, u, w = self.c, self.u, self.c.winfo_width()
        x, mark, y0 = 38 * u, "✓ done" if i.get("done") else "buying soon" if i.get("due") else "", y
        bg = c.create_rectangle(2 * u, y, w - 2 * u, y, width=0, fill=self.card)
        y += 7 * u
        self.text(12 * u, y, str(n + 1), 40 * u, self.muted)
        if mark:
            c.create_text(w - 12 * u, y, text=mark, anchor="ne", fill=GOOD, font=("Segoe UI", 9))
        wide = w - x - (110 if mark else 12) * u
        y = self.text(x, y, i.get("note") or i.get("title") or f"{i['name']} to level {i['to']}", wide, self.muted if i.get("done") else self.fg, 10, "note" not in i)
        if i.get("menu"):
            y = self.text(x, y, i["menu"], wide, self.muted, 9)
        if "name" in i and not i["done"]:
            y = self.text(x, y, "Its level isn't known yet." if i["level"] is None else f"now {i['level']}, " + ("the helper buys it" if i["buy"] else "you buy it"), wide, self.muted, 9)
        for k in i["costs"]:
            y = self.text(x, y, f"{num(k['cost'])} {k['what']}: " + ("✓ you have enough" if enough(k) else "not counted yet" if k["have"] is None else f"{num(k['cost'] - k['have'])} to go"),
                          wide, GOOD if enough(k) else self.muted, 9)
        y += 7 * u
        c.coords(bg, 2 * u, y0, w - 2 * u, y)
        self.rows.append((y0, y, i["id"]))
        return self.buttons(i, n, y) if i["id"] == self.open else y

    def buttons(self, i, n, y):
        u, w, no, last = self.u, self.c.winfo_width(), i["id"], len(self.f["items"]) - 1
        x0 = x = 38 * u
        y1 = y
        if "name" in i and i["level"] is not None and not i["done"]:
            x, y1 = self.button(x, y, " − ", (lambda: self.level(i, -1)) if i["to"] > i["level"] + 1 else None)
            t = self.c.create_text(x + 8 * u, (y + y1) / 2, text=f"to level {i['to']} of {i['most']}", anchor="w", fill=self.fg, font=("Segoe UI", 9))
            x, y1 = self.button(self.c.bbox(t)[2] + 8 * u, y, " + ", (lambda: self.level(i, 1)) if i["to"] < i["most"] else None)
            x, y1 = self.button(x + 20 * u, y, ("☑" if i["buy"] else "☐") + "  Buy it for me", lambda: self.buy(i))
            x, y = x0, y1 + 7 * u
        does = []
        if any(k["farm"] and not enough(k) for k in i["costs"]):
            does += [("Farm it next", lambda: self.act({"do": "farm", "id": no, "where": "next"})), ("Farm it last", lambda: self.act({"do": "farm", "id": no, "where": "bottom"}))]
        if n > 1:
            does.append(("Move to the top", lambda: self.move(n, 0, "top")))
        if n > 0:
            does.append(("Move up", lambda: self.move(n, n - 1, "up")))
        if n < last:
            does.append(("Move down", lambda: self.move(n, n + 1, "down")))
        if "title" in i:
            does.append(("Change", lambda: self.form(no)))
        does.append(("Sure? Click again", lambda: self.remove(no)) if self.sure == no else ("Bought or not needed: remove" if "title" in i else "Remove", lambda: self.ask(no)))
        for text, do in does:
            before, hot = set(self.c.find_all()), len(self.hot)
            colour = self.warn if text.startswith("Sure?") else LINE
            x1, y1 = self.button(x, y, text, do, colour)
            if x1 > w - 8 * u and x > x0:                                # it doesn't fit on this line any more
                self.c.delete(*set(self.c.find_all()) - before)
                del self.hot[hot:]
                y = y1 + 6 * u
                x1, y1 = self.button(x0, y, text, do, colour)
            x = x1 + 7 * u
        return y1 + 9 * u

    def menu_row(self, r, y):
        c, u, w = self.c, self.u, self.c.winfo_width()
        on = next((i for i in self.f["items"] if i.get("name") == r["name"]), None)
        full, y0, x, wide = r["level"] is not None and r["level"] >= r["most"], y, 26 * u, w - 110 * u
        y = self.text(x, y + 5 * u, r["name"], wide, self.fg, 10)
        s = "level not read yet" if r["level"] is None else f"level {r['level']} of {r['most']}"
        if r["next"]:
            s += f"   ·   next: {num(r['next']['price'])} {r['next']['what']}" + ("" if r["next"]["have"] is None else f", you have {num(r['next']['have'])}")
        y = self.text(x, y, s, wide, self.muted, 9) + 5 * u
        if full:
            c.create_text(w - 12 * u, (y0 + y) / 2, text="✓ full", anchor="e", fill=GOOD, font=("Segoe UI", 9))
        else:
            can = r["level"] is not None and not (on and on["to"] >= r["most"])
            self.button(w - 62 * u, y0 + 8 * u, " +1 " if on else "Add", (lambda: self.act({"do": "add", "name": r["name"]})) if can else None)
        return y

    # ---------------------------------------------------------------- the mouse and the keyboard
    def press(self, e):
        self.c.focus_set()
        x, y = self.c.canvasx(e.x), self.c.canvasy(e.y)
        do, r = self.under(x, y), self.at(y)
        if do:
            do()
        elif r:
            self.pick(None if self.open == r[2] else r[2])

    def hover(self, e):
        x, y = self.c.canvasx(e.x), self.c.canvasy(e.y)
        self.c.configure(cursor="hand2" if self.under(x, y) or self.at(y) else "")

    def pick(self, i):
        self.open, self.sure = i, None
        self.draw()

    def step(self, by):
        ids = [i["id"] for i in self.f["items"]]
        if ids:
            self.pick(ids[max(0, min(len(ids) - 1, ids.index(self.open) + by))] if self.open in ids else ids[0])

    def fold(self, title):
        self.shown ^= {title}
        self.draw()

    # ---------------------------------------------------------------- what you did: shown at once, then done by the helper
    def now(self, items, d):
        self.f, self.sure = {**self.f, "items": items}, None
        self.draw()
        self.act(d)

    def put(self, i, d, **new):
        self.now([{**x, **new} if x["id"] == i["id"] else x for x in self.f["items"]], {**d, "id": i["id"]})

    def level(self, i, by):
        self.put(i, {"do": "to", "to": i["to"] + by}, to=i["to"] + by)

    def buy(self, i):
        self.put(i, {"do": "buy", "on": not i["buy"]}, buy=not i["buy"])

    def move(self, n, to, do):
        items = list(self.f["items"])
        i = items.pop(n)
        self.now(items[:to] + [i] + items[to:], {"do": do, "id": i["id"]})

    def remove(self, no):
        self.open = None
        self.now([x for x in self.f["items"] if x["id"] != no], {"do": "remove", "id": no})


class Form:
    """The window for an upgrade from any other menu: to add one, or to change it (i, from the list's copy)."""

    def __init__(self, tab, i):
        self.tab, self.id, self.sent, self.rows = tab, i and i["id"], False, []
        card, fg, muted, warn = tab.colours
        self.paid = {v[0]: k for k, v in todo.PAID.items()}              # as it's shown -> what it's called
        self.top = top = tk.Toplevel(tab.f)
        top.title("Change the upgrade" if i else "Add an upgrade")
        top.configure(bg=card)
        top.resizable(False, False)
        top.transient(tab.f.winfo_toplevel())
        top.protocol("WM_DELETE_WINDOW", self.close)
        top.bind("<Escape>", lambda e: self.close())
        top.bind("<Return>", lambda e: self.ok())
        form = ttk.Frame(top, style="Card.TFrame", padding=(16, 14))
        form.pack()
        self.v = {k: tk.StringVar(top, (i or {}).get(k, "")) for k in ("title", "menu")}
        for row, (k, label) in enumerate((("title", "Name"), ("menu", "Its menu"))):
            tk.Label(form, text=label, bg=card, fg=fg).grid(row=row, column=0, sticky="w", pady=4, padx=(0, 10))
            e = ttk.Entry(form, textvariable=self.v[k], width=44)
            e.grid(row=row, column=1, sticky="w")
            if k == "title":
                e.focus_set()
        tk.Label(form, text="It costs", bg=card, fg=fg).grid(row=2, column=0, sticky="nw", pady=6, padx=(0, 10))
        self.costs = ttk.Frame(form, style="Card.TFrame")
        self.costs.grid(row=2, column=1, sticky="w")
        self.more = ttk.Button(form, text="One more thing it costs", command=self.cost_row)
        self.more.grid(row=3, column=1, sticky="w", pady=(4, 0))
        tk.Label(form, text="Numbers can be written like 200m or 1.5b. The helper shows how far along it is and can farm for it, but you buy it.",
                 bg=card, fg=muted, font=("Segoe UI", 9), justify="left", anchor="w", wraplength=430).grid(row=4, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self.err = tk.Label(form, text="", bg=card, fg=warn, justify="left", anchor="w", wraplength=430)
        self.err.grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))
        bt = ttk.Frame(form, style="Card.TFrame")
        bt.grid(row=6, column=0, columnspan=2, sticky="e", pady=(8, 0))
        self.go = ttk.Button(bt, text="Save" if i else "Add it", command=self.ok)
        self.go.pack(side="left", padx=8)
        ttk.Button(bt, text="Cancel", command=self.close).pack(side="left")
        for c in i["costs"] if i else [None]:
            self.cost_row(c)
        at = tab.f.winfo_toplevel()
        top.geometry(f"+{at.winfo_rootx() + 40}+{at.winfo_rooty() + 120}")

    def cost_row(self, c=None):
        f = ttk.Frame(self.costs, style="Card.TFrame")
        f.pack(anchor="w", pady=2)
        n, of = tk.StringVar(self.top, str(c["cost"]) if c else ""), tk.StringVar(self.top, todo.PAID[c["key"] if c else "Space Veins"][0])
        ttk.Entry(f, textvariable=n, width=16).pack(side="left", padx=(0, 8))
        ttk.Combobox(f, textvariable=of, values=list(self.paid), state="readonly", width=22).pack(side="left")
        self.rows.append((n, of))
        if len(self.rows) >= todo.MAX_COSTS:
            self.more.grid_remove()

    def close(self):
        self.top.destroy()
        if self.tab.dialog is self:
            self.tab.dialog = None

    def ok(self):
        if self.sent:
            return
        d = {"title": self.v["title"].get(), "menu": self.v["menu"].get(), "costs": [[self.paid[of.get()], n.get().strip()] for n, of in self.rows if n.get().strip()]}
        self.sent = True
        self.go.configure(state="disabled")
        self.tab.send({"do": "add", **d} if self.id is None else {"do": "edit", "id": self.id, **d}, self.answer)

    def answer(self, trouble):
        self.sent = False
        if not self.top.winfo_exists():                                  # closed in the meantime
            return self.tab.say(trouble)
        if not trouble:
            return self.close()
        self.go.configure(state="normal")
        self.err.configure(text=trouble)
