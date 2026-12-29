"""The Farming tab: the task list, where it is, and a small form to add or change a task."""
import tkinter as tk
from tkinter import ttk
import farming, readers

NO_BOMBS, RAINBOW, AUTO = "No bombing", "Bomb rainbow floors", "Autobomb: "
NUMBERS = "Numbers can be written like 200m or 1.5b."
BOMB_CHOICES = [NO_BOMBS, RAINBOW] + [AUTO + n for n in readers.BOMB_NAMES.values()]
MARK = {"done": "✓", "skipped": "–", "stuck": "!", "": " "}
COUNTS = {"contracts": [("done", "more contracts completed"), ("number", "contract number reached"),
                        ("points", "contract points in total")],
          "climb": [("total", "reached")], "level": [("total", "reached")]}
COUNTS_ELSE = [("total", "in total"), ("more", "more than now")]
HELP = {"star": "Finds the star's floor by itself and follows it when the stars move.",
        "contracts": "Goes to each contract's floor by itself, and looks at Contracts once after every rainbow floor it bombs. Ticks Auto Complete to begin with, and unticks it when "
                     "the goal is reached. It never presses Complete.",
        "climb": "Switches the game's Auto button (under the floor arrows) on, which takes the mine down floor by floor, until it's on this floor. "
                 "Then it switches Auto off again. Until: the floor's number, 1 to " + f"{readers.LAST[2]}."}


class FarmTab:
    def __init__(self, app, nb, colours):
        self.app, self.farm = app, app.engine.farm
        self.tasks = list(self.farm.tasks)
        self.shown, self.goals = None, {}
        card, fg, muted, warn = colours
        self.f = f = ttk.Frame(nb, padding=(0, 8))
        nb.add(f, text="Farming")

        top = ttk.Frame(f, style="Card.TFrame", padding=(10, 8))
        top.pack(fill="x")
        self.v_on, self.v_rep = tk.BooleanVar(value=self.farm.on), tk.BooleanVar(value=self.farm.repeat)
        ttk.Checkbutton(top, text="Farm this list", variable=self.v_on, command=self.switched).pack(side="left")
        ttk.Checkbutton(top, text="Repeat from the top", variable=self.v_rep,
                        command=lambda: self.farm.order("set_repeat", self.v_rep.get())).pack(side="left", padx=(18, 0))
        self.state = ttk.Label(top, text="", style="Muted.TLabel")
        self.state.pack(side="right")
        self.eta = ttk.Label(f, text="", style="Muted.TLabel", padding=(10, 0, 10, 6), anchor="e")      # time left, when it's done
        self.eta.pack(fill="x")

        mid = ttk.Frame(f, style="Card.TFrame", padding=(10, 4))
        mid.pack(fill="x", pady=(8, 0))
        self.box = tk.Listbox(mid, height=9, bg=card, fg=fg, relief="flat", highlightthickness=0, activestyle="none",
                              selectbackground="#3a3d47", selectforeground=fg, font=("Consolas", 10), exportselection=False)
        self.box.pack(side="left", fill="both", expand=True)
        self.box.bind("<<ListboxSelect>>", lambda e: self.show_task())
        side = ttk.Frame(mid, style="Card.TFrame")
        side.pack(side="right", padx=(10, 0))
        for text, cmd in (("Move up", lambda: self.move(-1)), ("Move down", lambda: self.move(1)), ("Remove", self.remove),
                          ("Skip current", lambda: self.farm.order("skip")), ("Start over", lambda: self.farm.order("rewind"))):
            ttk.Button(side, text=text, command=cmd, width=13).pack(pady=2)

        form = ttk.Frame(f, style="Card.TFrame", padding=(10, 8))
        form.pack(fill="x", pady=(8, 0))
        self.v = {k: tk.StringVar() for k in ("kind", "item", "goal", "count", "floor", "bombs")}
        self.w = {}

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
        self.w["kind"].bind("<<ComboboxSelected>>", lambda e: self.kind_changed())
        self.w["item"].bind("<<ComboboxSelected>>", lambda e: self.kind_changed())
        bt = ttk.Frame(form, style="Card.TFrame")
        bt.grid(row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))
        ttk.Button(bt, text="Add to the list", command=self.add).pack(side="left")
        ttk.Button(bt, text="Change the selected task", command=self.change).pack(side="left", padx=8)
        self.err = tk.Label(bt, text="", bg=card, fg=warn)
        self.err.pack(side="left", padx=6)
        self.help = tk.Label(form, text="", bg=card, fg=muted, font=("Segoe UI", 9), justify="left", anchor="w", wraplength=560)
        self.help.grid(row=4, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.v["kind"].set("Ore")
        self.v["bombs"].set(NO_BOMBS)
        self.kind_changed()
        self.refresh()

    # ---------------------------------------------------------------- the form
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
        why = farming.problem(t)
        self.err.configure(text=why[0].upper() + why[1:] + "." if why else "")
        return None if why else t

    def show_task(self):
        i = self.chosen()
        if i is None:
            return
        t = self.tasks[i]
        self.v["kind"].set(farming.KINDS[t["kind"]])
        self.v["item"].set(t.get("item") or "")
        self.kind_changed()
        self.v["goal"].set(farming.short(t["goal"]).replace(",", ""))
        self.v["count"].set(dict(self.counts()).get(t.get("count"), self.counts()[0][1]))
        self.v["floor"].set(str(t["floor"]) if t.get("floor") else "")
        self.v["bombs"].set({"none": NO_BOMBS, "rainbow": RAINBOW}.get(t["bombing"]) or AUTO + readers.BOMB_NAMES[t["bomb"]])
        self.err.configure(text="")

    # ---------------------------------------------------------------- the list
    def chosen(self):
        s = self.box.curselection()
        return s[0] if s and s[0] < len(self.tasks) else None

    def send(self, select=None):
        self.farm.order("set_tasks", list(self.tasks))
        self.draw(select)

    def add(self):
        t = self.from_form()
        if t:
            self.tasks.append(t)
            self.send(len(self.tasks) - 1)

    def change(self):
        i = self.chosen()
        if i is None:
            self.err.configure(text="Select a task in the list first.")
            return
        t = self.from_form()
        if t:
            self.tasks[i] = t
            self.send(i)

    def remove(self):
        i = self.chosen()
        if i is not None:
            del self.tasks[i]
            self.send(min(i, len(self.tasks) - 1) if self.tasks else None)

    def move(self, by):
        i = self.chosen()
        if i is not None and 0 <= i + by < len(self.tasks):
            self.tasks[i], self.tasks[i + by] = self.tasks[i + by], self.tasks[i]
            self.send(i + by)

    def switched(self):
        if self.v_on.get() and not self.tasks:
            self.v_on.set(False)
            self.err.configure(text="Add a task first.")
            return
        self.farm.order("switch", self.v_on.get())

    def draw(self, select=None):
        select = self.chosen() if select is None else select
        fm = self.farm
        now = fm.task() if fm.on else None
        marks = {id(t): m for t, m in zip(fm.tasks, fm.marks)}
        self.box.delete(0, "end")
        for i, t in enumerate(self.tasks):
            m = "▶" if t is now else "▷" if fm.on and i == fm.sub else MARK.get(marks.get(id(t), ""), " ")
            self.box.insert("end", f" {m} {i + 1}. {farming.title(t)}")
        if select is not None and 0 <= select < len(self.tasks):
            self.box.selection_set(select)

    def refresh(self):
        fm = self.farm
        if fm.orders.empty():
            if [id(t) for t in fm.tasks] != [id(t) for t in self.tasks]:
                self.tasks = list(fm.tasks)
            if self.v_on.get() != fm.on:
                self.v_on.set(fm.on)
            if self.v_rep.get() != fm.repeat:
                self.v_rep.set(fm.repeat)
        goals = {id(t): t["goal"] for t in self.tasks}
        i = self.chosen()
        if i is not None and self.goals.get(id(self.tasks[i]), goals[id(self.tasks[i])]) != goals[id(self.tasks[i])]:
            was, t = self.goals[id(self.tasks[i])], self.tasks[i]        # you spent some: the form shows the new goal too
            if self.v["goal"].get() == farming.short(was).replace(",", ""):
                self.v["goal"].set(farming.short(t["goal"]).replace(",", ""))
        self.goals = goals
        now = (tuple(goals.values()), fm.on, fm.at, fm.sub, tuple(fm.marks), tuple(id(t) for t in self.tasks))
        if now != self.shown:
            self.shown = now
            self.draw()
        self.state.configure(text=fm.status())
        self.eta.configure(text=fm.estimate())
        self.f.after(500, self.refresh)
