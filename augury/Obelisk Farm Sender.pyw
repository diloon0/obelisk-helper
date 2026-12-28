"""Obelisk Farm Sender: runs on Augury and sends farming tasks to the Obelisk Helper on the desktop.

Double-click to open. It needs only Python and Tailscale. Tasks you add here stay in this window until you
press Send; then they go to the desktop as one small file, which the helper reads and puts in its list.
(The helper's side is inbox.py. tests/test_sender.py checks that both know the same choices.)
"""
import ctypes, json, os, secrets, shutil, subprocess, tempfile, threading, time
import tkinter as tk
from tkinter import ttk

DESKTOP = "desktop-njl2th9"          # the desktop's name in Tailscale
TIMEOUT = 45                         # s before giving up on sending
MAX_TASKS = 50

# The same choices as the helper's Farming tab
ORES = ["Tin", "Copper", "Mithril", "Adamant", "Runite", "Citrine", "Amethyst", "Topaz", "Obsidian", "Demonite",
    "VR-Tin", "VR-Amethyst", "VR-Demonite", "VR-ERROR", "Lunarium", "Earth-C-137", "Meteorite", "Singularity",
    "Halium", "Blasphemite", "Angelite", "Elysium", "Enemite", "Beepboopium", "Radion-73", "Cranium", "Lapis",
    "Quartz", "Glacialite", "Twinklestone", "Sandcasium", "Clamite", "Thunderstone", "Crabrock", "Hailstone",
    "Frostbite", "Icebloom", "Pinguinus", "Macawrock", "Cocore"]
VEINS = ["Stone Veins", "Magma Veins", "Virtual Veins", "Space Veins", "Cloud Veins", "Atomic Veins", "Deepsea Veins",
    "Beach Veins", "Valley Veins"]
STARS = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius"]
BOMBS = {"gem": "Gem Bomb", "cherry": "Cherry Bomb", "battery": "Battery Bomb", "d20": "D20 Bomb", "veinmorpher":
    "Veinmorpher", "basic": "Basic Bomb", "chain": "Chain Bomb", "plenty": "Bomb Of Plenty", "exp": "Exp Bomb",
    "mega": "MEGABOMB", "purple": "Infinity Bomb", "transmuter": "Transmuter Bomb"}
FLOORS = {"Tin": [1, 2], "Copper": [1, 4], "Stone Veins": [1, 8], "Mithril": [3, 6], "Adamant": [5, 8], "Runite": [7,
    10], "Citrine": [9, 12], "Magma Veins": [9, 18], "Amethyst": [11, 14], "Topaz": [13, 16], "Obsidian": [15, 18],
    "Demonite": [17, 18], "VR-Tin": [19, 20], "VR-Amethyst": [19, 22], "Virtual Veins": [19, 24], "VR-Demonite": [21,
    24], "VR-ERROR": [23, 24], "Lunarium": [25, 26], "Earth-C-137": [25, 28], "Space Veins": [25, 30], "Meteorite":
    [27, 30], "Singularity": [29, 30], "Halium": [31, 32], "Blasphemite": [31, 34], "Cloud Veins": [31, 36],
    "Angelite": [33, 36], "Elysium": [35, 36], "Enemite": [37, 38], "Beepboopium": [37, 40], "Atomic Veins": [37, 42],
    "Radion-73": [39, 42], "Cranium": [41, 42], "Lapis": [43, 44], "Quartz": [43, 46], "Deepsea Veins": [43, 48],
    "Glacialite": [45, 48], "Twinklestone": [47, 48], "Sandcasium": [49, 50], "Clamite": [49, 52], "Beach Veins": [49,
    54], "Thunderstone": [51, 54], "Crabrock": [53, 54], "Hailstone": [55, 56], "Frostbite": [55, 58], "Valley Veins":
    [55, 60], "Icebloom": [57, 60], "Pinguinus": [59, 60], "Macawrock": [61, 62], "Cocore": [61, 62]}
LAST_FLOOR = 62

KINDS = {"level": "Player Level", "gold": "Gold", "ore": "Ore", "bar": "Bar", "vein": "Vein", "star": "Star",
         "contracts": "Contracts", "climb": "Climb to floor"}
ITEMS = {"ore": ORES, "bar": ORES, "vein": VEINS, "star": STARS}
UNIT = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}
COUNTS = {"contracts": [("done", "more contracts completed"), ("number", "contract number reached"),
                        ("points", "contract points in total")],
          "climb": [("total", "reached")], "level": [("total", "reached")]}
COUNTS_ELSE = [("total", "in total"), ("more", "more than now")]
NO_BOMBS, RAINBOW, AUTO = "No bombing", "Bomb rainbow floors", "Autobomb: "
BOMB_CHOICES = [NO_BOMBS, RAINBOW] + [AUTO + n for n in BOMBS.values()]
PLACES = [("end", "At the end of the list"), ("next", "Right after the current task"), ("replace", "Replace the whole list")]
KEEP = "Leave as it is"
LIST = [(None, KEEP), (True, "Turn on"), (False, "Turn off")]
BG, CARD, FG, MUTED, ACCENT, GOOD, WARN = "#1e1f24", "#2a2c33", "#e8e8ea", "#9a9ca5", "#7cc4ff", "#7ddc8a", "#ffb35c"


def number(text):
    """'200m' -> 200000000, '1,500' -> 1500; None if it isn't a number above 0."""
    t = str(text).strip().lower().replace(",", "").replace(" ", "")
    mult = UNIT.get(t[-1:], 1)
    try:
        v = float(t[:-1] if mult != 1 else t) * mult
    except ValueError:
        return None
    return int(round(v)) if 0 < v < 1e18 and round(v) > 0 else None


def short(v):
    for u, k in (("t", 1e12), ("b", 1e9), ("m", 1e6)):
        if v >= k:
            return f"{v / k:.4g}{u}"
    return f"{v:,}"


def title(t):
    """One line describing a task."""
    what = " ".join(x for x in (t["item"], KINDS[t["kind"]] if t["kind"] in ("bar", "star") or not t["item"] else "") if x)
    s = f"{what} {t['goal']}" if t["kind"] == "climb" else f"{what}: {short(t['goal'])} {dict(COUNTS.get(t['kind'], COUNTS_ELSE))[t['count']]}"
    s += f", floor {t['floor']}" if t["floor"] else ""
    return s + {"none": "", "rainbow": ", rainbow bombing"}.get(t["bombing"], f", autobomb {BOMBS.get(t['bomb'])}")


def instructions(tasks, where="end", on=None, repeat=None):
    """What the desktop gets. The id makes sure it's used only once, however often it's sent."""
    d = {"obelisk_farm": 1, "id": time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3), "where": where, "tasks": tasks}
    d.update({k: v for k, v in (("on", on), ("repeat", repeat)) if v is not None})
    return d


def tailscale():
    p = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Tailscale", "tailscale.exe")
    return p if os.path.exists(p) else shutil.which("tailscale")


def send(d):
    """Send it. -> None if it was delivered, else what went wrong."""
    exe = tailscale()
    if not exe:
        return "Tailscale isn't installed on this computer."
    folder = tempfile.mkdtemp(prefix="obelisk_farm_")
    path = os.path.join(folder, f"obelisk_farm_{d['id']}.json")
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
        r = subprocess.run([exe, "file", "cp", "--update-interval=0", path, DESKTOP + ":"], capture_output=True, text=True,
                           errors="replace", stdin=subprocess.DEVNULL, timeout=TIMEOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        if r.returncode == 0:
            return None
        said = (r.stderr or r.stdout).strip().splitlines()
        return "Tailscale couldn't send it: " + (said[-1][:160] if said else "no reason given")
    except subprocess.TimeoutExpired:
        return "The desktop didn't answer. Is it on, and is Tailscale connected on both computers?"
    except OSError as e:
        return f"Couldn't send it: {e}"
    finally:
        shutil.rmtree(folder, ignore_errors=True)


class Window:
    def __init__(self, root):
        self.root, self.tasks, self.pending, self.busy = root, [], None, False
        root.title("Obelisk Farm Sender")
        root.configure(bg=BG)
        st = ttk.Style(root)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=FG, fieldbackground=CARD, font=("Segoe UI", 10))
        st.configure("Card.TFrame", background=CARD)
        st.configure("TButton", background="#3a3d47", foreground=FG, borderwidth=0, padding=(10, 5))
        st.map("TButton", background=[("disabled", CARD), ("active", "#4a4e5a")], foreground=[("disabled", MUTED)])
        st.configure("Send.TButton", background=ACCENT, foreground=BG, font=("Segoe UI Semibold", 11))
        st.map("Send.TButton", background=[("disabled", CARD), ("active", "#a5d6ff")])
        st.configure("TEntry", foreground=FG, insertcolor=FG)
        st.map("TEntry", fieldbackground=[("disabled", BG)])
        st.configure("TCombobox", background=CARD, foreground=FG, arrowcolor=FG)
        st.map("TCombobox", fieldbackground=[("disabled", BG), ("readonly", CARD)], foreground=[("disabled", MUTED), ("readonly", FG)],
               selectbackground=[("readonly", CARD)], selectforeground=[("readonly", FG)])
        for k, v in (("background", CARD), ("foreground", FG), ("selectBackground", "#3a3d47"), ("selectForeground", FG)):
            root.option_add("*TCombobox*Listbox." + k, v)

        def card(text):
            tk.Label(root, text=text, bg=BG, fg=ACCENT, font=("Segoe UI Semibold", 11)).pack(anchor="w", padx=12, pady=(10, 3))
            f = ttk.Frame(root, style="Card.TFrame", padding=(10, 8))
            f.pack(fill="x", padx=12)
            return f
        self.v = {k: tk.StringVar() for k in ("kind", "item", "goal", "count", "floor", "bombs", "where", "on", "repeat")}
        self.w = {}

        def field(f, row, col, label, key, width, values=None):
            tk.Label(f, text=label, bg=CARD, fg=FG).grid(row=row, column=col, sticky="w", pady=4, padx=(0 if col == 0 else 14, 6))
            w = (ttk.Combobox(f, textvariable=self.v[key], values=values, state="readonly", width=width) if values is not None
                 else ttk.Entry(f, textvariable=self.v[key], width=width))
            w.grid(row=row, column=col + 1, sticky="w")
            self.w[key] = w
        f = card("1. Make a task")
        field(f, 0, 0, "Farm", "kind", 14, list(KINDS.values()))
        field(f, 0, 2, "Which", "item", 24, [])
        field(f, 1, 0, "Until", "goal", 16)
        field(f, 1, 2, "Counted as", "count", 24, [])
        field(f, 2, 0, "Floor", "floor", 16)
        field(f, 2, 2, "Bombs", "bombs", 24, BOMB_CHOICES)
        self.help = tk.Label(f, text="", bg=CARD, fg=MUTED, font=("Segoe UI", 9), justify="left", anchor="w", wraplength=520)
        self.help.grid(row=3, column=0, columnspan=4, sticky="w", pady=(4, 4))
        ttk.Button(f, text="Add this task", command=self.add).grid(row=4, column=0, columnspan=4, sticky="w")
        self.w["kind"].bind("<<ComboboxSelected>>", lambda e: self.kind_changed())
        self.w["item"].bind("<<ComboboxSelected>>", lambda e: self.kind_changed())
        self.w["goal"].bind("<Return>", lambda e: self.add())

        f = card("2. Tasks to send")
        self.box = tk.Listbox(f, height=6, width=72, bg=CARD, fg=FG, relief="flat", highlightthickness=0, activestyle="none",
                              selectbackground="#3a3d47", selectforeground=FG, font=("Consolas", 10), exportselection=False)
        self.box.pack(fill="x")
        ttk.Button(f, text="Remove the selected task", command=self.remove).pack(anchor="w", pady=(6, 0))

        f = card("3. Send")
        field(f, 0, 0, "Put them", "where", 28, [n for _, n in PLACES])
        field(f, 1, 0, "Farm this list", "on", 28, [n for _, n in LIST])
        field(f, 2, 0, "Repeat from the top", "repeat", 28, [n for _, n in LIST])
        self.go = ttk.Button(f, text="Send to the desktop", style="Send.TButton", command=self.send)
        self.go.grid(row=0, column=2, rowspan=3, padx=(24, 0))
        self.note = tk.Label(root, text="", bg=BG, fg=MUTED, justify="left", anchor="w", wraplength=560, height=2)
        self.note.pack(fill="x", padx=12, pady=8)
        for k, x in (("kind", "Vein"), ("bombs", NO_BOMBS), ("where", PLACES[0][1]), ("on", KEEP), ("repeat", KEEP)):
            self.v[k].set(x)
        self.kind_changed()

    def say(self, text, colour=MUTED):
        self.note.configure(text=text, fg=colour)

    def kind(self):
        return {n: k for k, n in KINDS.items()}[self.v["kind"].get()]

    def counts(self):
        return COUNTS.get(self.kind(), COUNTS_ELSE)

    def kind_changed(self):
        k = self.kind()
        its = ITEMS.get(k, [])
        self.w["item"].configure(values=its, state="readonly" if its else "disabled")
        if self.v["item"].get() not in its:
            self.v["item"].set(its[0] if its else "")
        names = [n for _, n in self.counts()]
        self.w["count"].configure(values=names)
        if self.v["count"].get() not in names:
            self.v["count"].set(names[0])
        own = k in ("star", "contracts", "climb")
        self.w["floor"].configure(state="disabled" if own else "normal")
        if own:
            self.v["floor"].set("")
        fl = FLOORS.get(self.v["item"].get())
        self.help.configure(text=f"Farms on the deepest floor with the game's Auto button on, until this floor (1 to {LAST_FLOOR}) is "
                                 "unlocked. Until: the floor's number." if k == "climb" else ("The helper finds the floor by itself." if own else
                                  f"Found on floors {fl[0]} to {fl[1]}. Leave Floor empty and the helper picks one." if fl else
                                  "Leave Floor empty to farm wherever the mine is.") + " Numbers can be written like 200m or 1.5b.")

    def from_form(self):
        """-> (task, None) or (None, what's wrong)."""
        k, fl, b = self.kind(), self.v["floor"].get().strip(), self.v["bombs"].get()
        goal = number(self.v["goal"].get())
        if goal is None:
            return None, "Enter a goal number in \"Until\"."
        if k == "climb" and goal > LAST_FLOOR:
            return None, f"The floor to climb to must be 1 to {LAST_FLOOR}."
        if fl and not (fl.isascii() and fl.isdigit() and 1 <= int(fl) <= LAST_FLOOR):
            return None, f"The floor must be 1 to {LAST_FLOOR}, or empty."
        auto = {n: c for c, n in BOMBS.items()}.get(b[len(AUTO):]) if b.startswith(AUTO) else None
        return {"kind": k, "item": self.v["item"].get() or None, "goal": goal,
                "count": {n: c for c, n in self.counts()}[self.v["count"].get()], "floor": int(fl) if fl else None,
                "bombing": "auto" if auto else "rainbow" if b == RAINBOW else "none", "bomb": auto}, None

    def draw(self):
        self.box.delete(0, "end")
        for i, t in enumerate(self.tasks, 1):
            self.box.insert("end", f" {i}. {title(t)}")

    def add(self):
        if self.busy:
            return
        t, why = self.from_form()
        if t and len(self.tasks) >= MAX_TASKS:
            t, why = None, f"That's the most one message can hold ({MAX_TASKS} tasks). Send these first."
        if not t:
            return self.say(why, WARN)
        self.tasks.append(t)
        self.draw()
        self.say("Added. Nothing is sent until you press Send.")

    def remove(self):
        s = self.box.curselection()
        if s and not self.busy:
            del self.tasks[s[0]]
            self.draw()

    def message(self):
        """-> (instructions, None) or (None, what's wrong). The same choices again keep the same id: a second
        try after a hiccup can't add the tasks twice."""
        on, rep = ({n: v for v, n in LIST}[self.v[k].get()] for k in ("on", "repeat"))
        where = {n: k for k, n in PLACES}[self.v["where"].get()] if self.tasks else "end"
        if not self.tasks and on is None and rep is None:
            return None, "Add a task first."
        d = instructions(list(self.tasks), where, on, rep)
        if self.pending and {**self.pending, "id": 0} == {**d, "id": 0}:
            d = self.pending
        self.pending = d
        return d, None

    def send(self):
        if self.busy:
            return
        d, why = self.message()
        if not d:
            return self.say(why, WARN)
        self.busy, out = True, []
        self.go.configure(state="disabled")
        self.say("Sending...")
        threading.Thread(target=lambda: out.append(send(d)), daemon=True).start()

        def wait():
            if out:
                self.sent(out[0])
            else:
                self.root.after(150, wait)
        wait()

    def sent(self, trouble):
        self.busy = False
        self.go.configure(state="normal")
        if trouble:
            return self.say(trouble + " Your tasks are still here: press Send to try again.", WARN)
        self.tasks, self.pending = [], None
        for k in ("on", "repeat"):
            self.v[k].set(KEEP)
        self.v["where"].set(PLACES[0][1])
        self.draw()
        self.say("Delivered to the desktop. The helper reads it within about 10 seconds, or after lockdown hours.", GOOD)


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)       # sharp text
    except (AttributeError, OSError):
        pass
    root = tk.Tk()
    Window(root)
    root.resizable(False, False)
    root.mainloop()


if __name__ == "__main__":
    main()
