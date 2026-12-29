"""The Farming tab: the task list (tasklist.py) and a small window to add or change a task. The list itself belongs to the
helper's own thread: this tab gets a copy of it twice a second, and asks for changes just like the phone does (phone_list.py)."""
import queue, time
import tkinter as tk
from tkinter import ttk
import farming, phone_list, readers, tasklist      # (phone_list imports this file, too: neither uses the other while loading)

NO_BOMBS, RAINBOW, AUTO = "No bombing", "Bomb rainbow floors", "Autobomb: "
NUMBERS = "Numbers can be written like 200m or 1.5b."
BOMB_CHOICES = [NO_BOMBS, RAINBOW] + [AUTO + n for n in readers.BOMB_NAMES.values()]
COUNTS = {"contracts": [("done", "more contracts completed"), ("number", "contract number reached"),
                        ("points", "contract points in total")],
          "climb": [("total", "reached")], "level": [("total", "reached")]}
COUNTS_ELSE = [("total", "in total"), ("more", "more than now")]
WHERE = {"Next, after the current task": "next", "As the current task": "now", "At the bottom of the list": "bottom"}
HELP = {"star": "Finds the star's floor by itself and follows it when the stars move.",
        "contracts": "Goes to each contract's floor by itself, and looks at Contracts once after every rainbow floor it bombs. Ticks Auto Complete to begin with, and unticks it when "
                     "the goal is reached. It never presses Complete.",
        "climb": "Switches the game's Auto button (under the floor arrows) on, which takes the mine down floor by floor, until it's on this floor. "
                 "Then it switches Auto off again. Until: the floor's number, 1 to " + f"{readers.LAST[2]}."}


class Tab:
    """A tab whose list belongs to the helper's thread: this one gets copies of it, and asks for changes. Also the To do tab's."""
    EVERY, NAME = .5, "Farming"                  # s between two looks at the list; how the log calls it

    def __init__(self, app, colours):
        self.app, self.farm, self.colours = app, app.engine.farm, colours
        self.answers = queue.SimpleQueue()       # from the helper's thread: (who to tell about a change or None, trouble or "", what was done, the list)
        self.waiting, self.asked, self.next, self.dialog = 0, False, 0.0, None

    def refresh(self):
        while not self.answers.empty():
            tell, trouble, said, f = self.answers.get()
            if tell:
                self.waiting -= 1
                tell(trouble)
                self.done(trouble, said)
            else:
                self.asked = False
            if f and (trouble or not self.waiting):   # (a copy from before your latest change would undo it on the screen)
                self.show(f)
        if not self.asked and time.time() > self.next and self.f.winfo_ismapped():
            self.asked, self.next = True, time.time() + self.EVERY
            self.farm.order("call", lambda farm: self.answers.put((None, "", "", self.look(farm))))
        self.f.after(100, self.refresh)

    def send(self, d, tell=None):
        """tell(trouble or "") once the helper has done it (or refused to)."""
        self.waiting += 1

        def job(farm):
            trouble, said, f = "", "", None
            try:
                said = self.apply(farm, d)
            except phone_list.Refused as e:
                trouble = str(e)
            except Exception as e:
                trouble = "That didn't work. The log says why."
                farm.log(f"{self.NAME}: couldn't do that: {e!r}")
            finally:
                try:
                    f = self.look(farm)
                finally:
                    self.answers.put((tell or self.say, trouble, said, f))
        self.farm.order("call", job)

    def done(self, trouble, said):
        """A change was made, or refused."""


class FarmTab(Tab):
    def __init__(self, app, nb, colours):
        super().__init__(app, colours)
        card, fg, muted, warn = colours
        self.f = f = ttk.Frame(nb, padding=(0, 8))
        nb.add(f, text="Farming")

        top = ttk.Frame(f, style="Card.TFrame", padding=(10, 8))
        top.pack(fill="x")
        self.v_on, self.v_rep, self.v_skip = tk.BooleanVar(), tk.BooleanVar(), tk.BooleanVar()
        for text, var, do in (("Farm this list", self.v_on, lambda: self.send({"do": "switch", "on": self.v_on.get()})),
                              ("Repeat from the top", self.v_rep, lambda: self.send({"do": "repeat", "on": self.v_rep.get()})),
                              ("Skipped tasks go to the bottom", self.v_skip, lambda: self.send({"do": "skip_to", "to": "bottom" if self.v_skip.get() else "next"}))):
            ttk.Checkbutton(top, text=text, variable=var, command=do).pack(side="left", padx=(0, 18))
        low = ttk.Frame(f, style="Card.TFrame", padding=(10, 8))
        low.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(low, text="Add a task", command=lambda: self.open_form(None)).pack(side="left")
        self.over = ttk.Button(low, text="Start over from the top", command=self.start_over, width=22)
        self.over.pack(side="left", padx=8)
        self.said = tk.Label(low, text="", bg=card, fg=muted, font=("Segoe UI", 9), anchor="w", justify="left", wraplength=280)
        self.said.pack(side="left", fill="x", expand=True, padx=6)
        self.list = tasklist.TaskList(f, colours, self.send, self.open_form)
        self.list.pack(fill="both", expand=True, pady=(8, 0))
        self.show(self.look(self.farm))                          # (the helper's thread hasn't started yet)
        self.refresh()

    # ---------------------------------------------------------------- on the helper's thread
    @staticmethod
    def look(farm):
        return {**farm.summary(), "rev": phone_list.rev(farm)}

    @staticmethod
    def apply(farm, d):
        phone_list.apply(farm, d, "in the window")

    # ---------------------------------------------------------------- in the window

    def show(self, f):
        self.v_on.set(f["on"])
        self.v_rep.set(f["repeat"])
        self.v_skip.set(f["skip_to"] == "bottom")
        self.list.show(f, self.app.engine.running)

    def say(self, text):
        self.said.configure(text=text, fg=self.colours[3])

    def start_over(self):
        if self.over.cget("text").startswith("Sure"):
            self.over.configure(text="Start over from the top")
            return self.send({"do": "rewind"})
        self.over.configure(text="Sure? Click again")
        self.f.after(4000, lambda: self.over.configure(text="Start over from the top"))

    def open_form(self, i):
        if self.dialog:
            self.dialog.close()
        t = next((t for t in self.list.f["tasks"] if t["id"] == i), None)
        if i is None or t:
            self.dialog = Form(self, t)


class Form:
    """The window to add a task, or to change one (t, from the list's copy)."""

    def __init__(self, tab, t):
        self.tab, self.id, self.task, self.sent = tab, t and t["id"], t and t["task"], False
        card, fg, muted, warn = tab.colours
        self.top = top = tk.Toplevel(tab.f)
        top.title("Change the task" if t else "Add a task")
        top.configure(bg=card)
        top.resizable(False, False)
        top.transient(tab.f.winfo_toplevel())
        top.protocol("WM_DELETE_WINDOW", self.close)
        top.bind("<Escape>", lambda e: self.close())
        top.bind("<Return>", lambda e: self.ok())
        form = ttk.Frame(top, style="Card.TFrame", padding=(16, 14))
        form.pack()
        self.v = {k: tk.StringVar(top) for k in ("kind", "item", "goal", "count", "floor", "bombs", "where")}
        self.w, self.exact = {}, (None, None)

        def field(row, col, label, key, width, values=None):
            tk.Label(form, text=label, bg=card, fg=fg).grid(row=row, column=col, sticky="w", pady=4, padx=(0 if col == 0 else 14, 6))
            w = (ttk.Combobox(form, textvariable=self.v[key], values=values, state="readonly", width=width) if values is not None
                 else ttk.Entry(form, textvariable=self.v[key], width=width))
            w.grid(row=row, column=col + 1, sticky="w")
            self.w[key] = w
        field(0, 0, "Farm", "kind", 14, list(farming.KINDS.values()))
        field(0, 2, "Which", "item", 18, [])
        field(1, 0, "Until", "goal", 16)
        field(1, 2, "Counted as", "count", 24, [])
        field(2, 0, "Floor", "floor", 16)
        field(2, 2, "Bombs", "bombs", 24, BOMB_CHOICES)
        if not t:
            field(3, 0, "Put it", "where", 24, list(WHERE))
            self.w["where"].grid(columnspan=3)
            self.v["where"].set(next(iter(WHERE)))
        self.w["kind"].bind("<<ComboboxSelected>>", lambda e: self.kind_changed())
        self.w["item"].bind("<<ComboboxSelected>>", lambda e: self.kind_changed())
        self.help = tk.Label(form, text="", bg=card, fg=muted, font=("Segoe UI", 9), justify="left", anchor="w", wraplength=520)
        self.help.grid(row=4, column=0, columnspan=4, sticky="w", pady=(8, 0))
        self.err = tk.Label(form, text="", bg=card, fg=warn, justify="left", anchor="w", wraplength=520)
        self.err.grid(row=5, column=0, columnspan=4, sticky="w", pady=(6, 0))
        bt = ttk.Frame(form, style="Card.TFrame")
        bt.grid(row=6, column=0, columnspan=4, sticky="e", pady=(8, 0))
        self.go = ttk.Button(bt, text="Save" if t else "Add it", command=self.ok)
        self.go.pack(side="left", padx=8)
        ttk.Button(bt, text="Cancel", command=self.close).pack(side="left")
        self.v["kind"].set("Ore")
        self.v["bombs"].set(NO_BOMBS)
        self.kind_changed()
        if t:
            self.fill(self.task)
        at = tab.f.winfo_toplevel()
        top.geometry(f"+{at.winfo_rootx() + 40}+{at.winfo_rooty() + 120}")
        self.w["goal"].focus_set()

    def close(self):
        self.top.destroy()
        if self.tab.dialog is self:
            self.tab.dialog = None

    def kind(self):
        return {n: k for k, n in farming.KINDS.items()}[self.v["kind"].get()]

    def counts(self):
        return COUNTS.get(self.kind(), COUNTS_ELSE)

    def kind_changed(self):
        k = self.kind()
        its = farming.items(k)
        self.w["item"].configure(values=its, state="readonly" if its else "disabled")
        if self.v["item"].get() not in its:
            self.v["item"].set(its[0] if its else "")
        names = [n for _, n in self.counts()]
        self.w["count"].configure(values=names)
        if self.v["count"].get() not in names:
            self.v["count"].set(names[0])
        own = k in farming.OWN_FLOOR
        self.w["floor"].configure(state="disabled" if own else "normal")
        if own:
            self.v["floor"].set("")
        self.help.configure(text=HELP.get(k, "Leave Floor empty to farm wherever the mine is. " + NUMBERS
                                              if k in farming.CHEAP else self.floors_help()))

    def floors_help(self):
        fl, own = readers.FLOORS.get(self.v["item"].get()), farming.SPECIAL.get(self.v["item"].get())
        if own:
            return (f"Leave Floor empty and it goes to floor {own['floor']}. Drones and chain bombs are paused during this task "
                    "and set going again after it. ") + NUMBERS
        return (f"Found on floors {fl[0]} to {fl[-1]}. Leave Floor empty and it goes to one of them by itself. " if fl
                else "Leave Floor empty to farm wherever the mine is. ") + NUMBERS

    def from_form(self):
        """-> a task, or None (the reason is shown)."""
        k, fl, b = self.kind(), self.v["floor"].get().strip(), self.v["bombs"].get()
        t = {"kind": k, "item": self.v["item"].get() or None, "goal": farming.parse(self.v["goal"].get()),
             "count": {n: c for c, n in self.counts()}[self.v["count"].get()],
             "floor": (int(fl) if fl.isdigit() else -1) if fl else None,
             "bombing": "none" if b == NO_BOMBS else "rainbow" if b == RAINBOW else "auto",
             "bomb": {n: c for c, n in readers.BOMB_NAMES.items()}.get(b[len(AUTO):]) if b.startswith(AUTO) else None}
        if self.v["goal"].get() == self.exact[0]:                # untouched: the exact number, not the short one
            t["goal"] = self.exact[1]
        why = farming.problem(t)
        self.err.configure(text=why[0].upper() + why[1:] + "." if why else "")
        return None if why else t

    def fill(self, t):
        self.v["kind"].set(farming.KINDS[t["kind"]])
        self.v["item"].set(t.get("item") or "")
        self.kind_changed()
        self.v["goal"].set(farming.short(t["goal"]).replace(",", ""))
        self.exact = (self.v["goal"].get(), t["goal"])
        self.v["count"].set(dict(self.counts()).get(t.get("count"), self.counts()[0][1]))
        self.v["floor"].set(str(t["floor"]) if t.get("floor") else "")
        self.v["bombs"].set({"none": NO_BOMBS, "rainbow": RAINBOW}.get(t["bombing"]) or AUTO + readers.BOMB_NAMES[t["bomb"]])

    def ok(self):
        if self.sent:
            return
        new = self.from_form()
        if not new:
            return
        f = self.tab.list.f
        if self.id is None:
            d = {"do": "add", "task": new, "where": WHERE[self.v["where"].get()]}
        else:
            now = next((t["task"] for t in f["tasks"] if t["id"] == self.id), None)
            if now != self.task:                                 # it was done, removed, or you spent some and the goal is another one
                self.task = now
                return self.err.configure(text="That task isn't in the list any more." if now is None else
                                          f"The list changed in the meantime: it's \"{farming.title(now)}\" now. Press Save again if yours is right.")
            d = {"do": "change", "id": self.id, "task": new, "rev": f["rev"]}
        self.sent = True
        self.go.configure(state="disabled")
        self.tab.send(d, self.answer)

    def answer(self, trouble):
        self.sent = False
        if not self.top.winfo_exists():                          # closed in the meantime
            return self.tab.say(trouble)
        if not trouble:
            return self.close()
        self.go.configure(state="normal")
        self.err.configure(text=trouble)
