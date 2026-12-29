"""The farming list in the window: the current task in a big slot, what's up next below it, what's over folded at the bottom.
Drag a task onto the slot to farm it now, or anywhere else in the list; drag it to the left for its Delete button; click it
for all its buttons. The phone page (phone/app.js) works the same way. This file only draws and asks: farmtab.py does it."""
import tkinter as tk
from tkinter import ttk

LINE, RED, AIM, GHOST, GOOD, ACCENT = "#3a3d47", "#d9534a", "#2f3b49", "#3a3d47", "#7ddc8a", "#7cc4ff"
OVER = {"done": "✓ done", "skipped": "skipped", "stuck": "! stuck"}
SLOT = "slot"


def split(f):
    """-> the tasks that are over, the current one (or None), the ones to come"""
    idle = f["finished"] and not f["on"]
    n = f["at"] + bool(idle)
    return f["tasks"][:n], None if idle or not f["tasks"] else f["tasks"][f["at"]], f["tasks"][f["at"] + 1:]


def _settle(f, over, queue, was):
    f = {**f, "tasks": over + queue, "at": len(over) if queue else max(0, len(over) - 1), "finished": bool(over and not queue)}
    f["on"] = f["on"] and bool(queue)
    if not queue or queue[0] is not was:                                 # another one is farmed now
        f.update(tasks=[{k: v for k, v in t.items() if k != "meanwhile"} for t in f["tasks"]], why="", eta="",
                 status="Getting set up" if f["on"] else "Off")
    f["can_skip"] = f["on"] and len(queue) > 1
    return f


def _parts(f, i):
    n = f["at"] + bool(f["finished"])
    return ([t for t in f["tasks"][:n] if t["id"] != i], [t for t in f["tasks"][n:] if t["id"] != i],
            None if f["finished"] or not f["tasks"] else f["tasks"][f["at"]])


def moved(f, i, to):
    """The list as it will be once task i is in the slot, above the task with id `to`, or (None) at the bottom."""
    over, queue, was = _parts(f, i)
    t = next(t for t in f["tasks"] if t["id"] == i)
    j = 0 if to == SLOT else len(queue) if to is None else [x["id"] for x in queue].index(to)
    queue.insert(j, {**t, "mark": ""} if t["mark"] else t)
    return _settle(f, over, queue, was)


def without(f, i):
    return _settle(f, *_parts(f, i))


def skipped(f):
    over, cur, nxt = split(f)
    if not nxt:                                                          # (repeating: the helper starts over)
        return f
    return _settle(f, over, [*nxt, cur] if f["skip_to"] == "bottom" else [nxt[0], cur, *nxt[1:]], cur)


def numbers(t):
    part = f"{100 * t['part']:.1f}".removesuffix(".0") + "%  ·  " if "part" in t else ""
    if "got" in t:
        return f"{part}{t['got']} so far, {t.get('left', '?')} to go"
    return f"{part}{t['value']} now, {t.get('left', '?')} to go" if "value" in t else ""


class Board(ttk.Frame):
    """A list that's drawn, with a scrollbar: also the to-do list's (todotab.py)."""

    def __init__(self, parent, colours):
        super().__init__(parent, style="Card.TFrame")
        self.card, self.fg, self.muted, self.warn = colours
        self.f = self.open = self.sure = None                            # what's shown; the row whose buttons are out; the one you're asked about
        self.hot, self.rows = [], []                                     # what can be clicked; each row's place
        self.u = self.winfo_fpixels("1i") / 96                           # a pixel at 100% display scaling
        self.c = c = tk.Canvas(self, bg=self.card, highlightthickness=0, height=int(330 * self.u), yscrollincrement=1, takefocus=True)
        bar = ttk.Scrollbar(self, command=c.yview)
        c.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        c.pack(side="left", fill="both", expand=True)
        c.bind("<Configure>", lambda e: self.draw())
        c.bind("<MouseWheel>", self.wheel)

    def text(self, x, y, s, w, colour, size=10, bold=False, tags=()):
        """-> where it ends"""
        i = self.c.create_text(x, y, text=s, width=w, anchor="nw", fill=colour, font=("Segoe UI Semibold" if bold else "Segoe UI", size), tags=tags)
        return self.c.bbox(i)[3]

    def button(self, x, y, s, do, colour=LINE, tags=()):
        """-> its right and lower edge. do = None: it can't be clicked now."""
        c, p = self.c, 9 * self.u
        i = c.create_text(x + p, y + p * .55, text=s, anchor="nw", fill=("#6b6e78" if not do else self.fg) if colour == LINE else "#33210a", font=("Segoe UI", 9), tags=tags)
        b = c.bbox(i)
        x1, y1 = b[2] + p, b[3] + p * .55
        c.tag_lower(c.create_rectangle(x, y, x1, y1, fill=colour, width=0, tags=tags), i)
        if do:
            self.hot.append((x, y, x1, y1, do))
        return x1, y1

    def at(self, y):
        return next((r for r in self.rows if r[0] <= y < r[1]), None)

    def under(self, x, y):
        """What a click there does, or None."""
        return next((h[4] for h in self.hot if h[0] <= x < h[2] and h[1] <= y < h[3]), None)

    def wheel(self, e):
        self.c.yview_scroll(int(-e.delta / 120 * 48 * self.u), "units")

    def ask(self, i):
        """The "Sure?" button of row i, for 4 s."""
        self.sure = i
        self.draw()

        def forget():
            if self.sure == i:
                self.sure = None
                self.draw()
        self.after(4000, forget)


class TaskList(Board):
    """act(d) = do what the phone would ask for (phone_list.apply); form(id) = change that task."""

    def __init__(self, parent, colours, act, form):
        super().__init__(parent, colours)
        self.act, self.form, self.live = act, form, False
        self.swiped = self.grab = None
        self.unfold, self.slot = False, (0, 0)                           # the finished ones are shown; the slot's place
        for on, do in (("<ButtonPress-1>", self.press), ("<B1-Motion>", self.motion), ("<ButtonRelease-1>", self.release),
                       ("<Motion>", self.hover), ("<Escape>", self.escape), ("<Delete>", self.delete_key),
                       ("<Return>", lambda e: self.open is not None and self.form(self.open)), ("<Up>", lambda e: self.step(-1)), ("<Down>", lambda e: self.step(1))):
            self.c.bind(on, do)

    # ---------------------------------------------------------------- drawing
    def show(self, f, live):
        """f = farming.summary(), live = the helper is running"""
        if (f, live) == (self.f, self.live):
            return
        self.f, self.live = f, live
        ids = [t["id"] for t in f["tasks"]]
        self.open, self.swiped = (i if i in ids else None for i in (self.open, self.swiped))
        if self.grab and self.grab["id"] not in ids:
            self.grab = None
        if not (self.grab and self.grab["mode"]):                        # (never under your mouse: it's drawn when you let go)
            self.draw()

    def lines(self, t, place):
        """What a row says -> [(text, colour, size, bold)], None = its bar"""
        f, out = self.f, [(t["title"], self.muted if place == "over" else self.fg, 14 if place == SLOT else 10, place != "over")]

        def line(s, colour=self.muted, size=9):
            if s:
                out.append((s, colour, size, False))
        if place == "over":
            line(OVER.get(t["mark"], "over") + (f", farmed for {t['span']}" if "span" in t else ""), {"done": GOOD, "stuck": self.warn}.get(t["mark"], self.muted))
        elif place == SLOT:
            if "part" in t:
                out.append(None)
            line(numbers(t), self.fg, 10)
            if f["finished"]:
                line("Finished. It keeps going until you pick another task.")
            elif not f["on"]:
                line("The list is switched off.")
            else:
                line(f["why"], self.warn)
                if not f["why"] and not f["status"].endswith(" to go"):
                    line(f["status"])
                line(f["eta"] if self.live and not f["why"] and f["eta"] else f"About {t['eta']} left at its last pace" if "eta" in t else "")
            line(f"Farmed for {t['span']} so far" if "span" in t else "")
        else:
            eta = f"about {t['eta']} left" + ("" if t.get("meanwhile") else " at its last pace") if "eta" in t else ""
            line("   ·   ".join(x for x in (numbers(t), "" if t.get("meanwhile") else eta) if x))
            line("Farmed right now, meanwhile" + (": " + eta if eta else "") if t.get("meanwhile") else "", GOOD)
            if t.get("part"):
                out.append(None)
        return out

    def row(self, t, y, place, dx=0.0, ghost=False):
        """Draw a task at y. -> where it ends"""
        c, u, w, i = self.c, self.u, self.c.winfo_width(), t["id"]
        x, right, tags = 12 * u, w - 44 * u, ("ghost",) if ghost else ()
        bg = c.create_rectangle(dx + 2 * u, y, w - 2 * u + dx, y, width=0, fill=GHOST if ghost else AIM if place == SLOT and self.aims() else self.card, tags=tags)
        y1 = y + 7 * u
        for part in self.lines(t, place):
            if part is None:
                h = (8 if place == SLOT else 4) * u
                c.create_rectangle(x + dx, y1 + 4 * u, right + dx, y1 + 4 * u + h, fill="#24262c" if ghost else LINE, width=0, tags=tags)
                c.create_rectangle(x + dx, y1 + 4 * u, x + dx + (right - x) * t["part"], y1 + 4 * u + h, fill=ACCENT, width=0, tags=tags)
                y1 += h + 8 * u
            else:
                y1 = self.text(x + dx, y1, part[0], right - x, *part[1:], tags=tags)
        y1 += 7 * u
        c.coords(bg, dx + 2 * u, y, w - 2 * u + dx, y1)
        grip = not (place == SLOT and self.f["finished"])
        if grip:
            c.create_text(w - 24 * u + dx, (y + y1) / 2, text="≡", fill=self.muted, font=("Segoe UI", 15), tags=tags)
        if ghost:
            return y1
        if dx:                                                           # it covers less of the red button the less it's moved
            c.create_rectangle(w - 2 * u + dx, y, w - 2 * u, y1, fill=RED, width=0)
            if -dx > 60 * u:
                c.create_text(w - 2 * u + dx / 2, (y + y1) / 2, text="Delete", fill="white", font=("Segoe UI Semibold", 10))
            self.hot.append((w + dx, y, w, y1, lambda: self.remove(i)))
        self.rows.append((y, y1, i, place, grip))
        return self.buttons(t, y1, place) if i == self.open else y1

    def buttons(self, t, y, place):
        u, i, nxt = self.u, t["id"], [x["id"] for x in split(self.f)[2]]
        j, x, y1 = nxt.index(i) if i in nxt else -1, 12 * self.u, y
        todo = []
        if place != SLOT:
            todo.append(("Farm this now", lambda: self.put(i, SLOT)))
        if j > 0:
            todo.append(("Move up", lambda: self.put(i, nxt[j - 1])))
        if 0 <= j < len(nxt) - 1:
            todo.append(("Move down", lambda: self.put(i, nxt[j + 2] if j + 2 < len(nxt) else None)))
        if place == "over":
            todo.append(("Put it back in the list", lambda: self.put(i, None)))
        elif not self.f["finished"]:
            todo.append(("Change", lambda: self.form(i)))
        for text, do in todo:
            x, y1 = self.button(x, y, text, do)
            x += 7 * u
        x, y1 = self.button(x, y, "Sure? Click again", lambda: self.remove(i), self.warn) if self.sure == i else self.button(x, y, "Delete", lambda: self.ask(i))
        return y1 + 9 * u

    def aims(self):
        return bool(self.grab and self.grab["mode"] == "drag" and self.grab["to"] == SLOT and self.grab["from"] != SLOT)

    def draw(self):
        if not self.f or self.c.winfo_width() < 50:
            return
        c, u, w, f, g = self.c, self.u, self.c.winfo_width(), self.f, self.grab
        over, cur, nxt = split(f)
        lifted = g["id"] if g and g["mode"] == "drag" else None
        shift = lambda t: g["dx"] if g and g["mode"] == "swipe" and g["id"] == t["id"] else -92 * u if t["id"] == self.swiped else 0      # noqa: E731
        c.delete("all")
        self.hot, self.rows = [], []
        box = c.create_rectangle(1, 1, w - 2, 2, outline=ACCENT if self.aims() else LINE, width=2, fill=AIM if self.aims() else self.card)
        y = self.text(12 * u, 7 * u, "Current task", w, ACCENT, 9, True)
        if cur and cur["id"] != lifted:
            y = self.row(cur, y, SLOT, shift(cur))
        else:
            y = self.text(12 * u, y + 12 * u, "The next task moves up." if lifted is not None and cur and nxt else "Drag a task here to farm it." if f["tasks"] else "Add a task to begin.",
                          w, self.muted) + 14 * u
        if cur and f["can_skip"] and lifted is None:
            y = self.button(12 * u, y, "Skip this task", self.skip)[1] + 10 * u
        if lifted is not None:
            y = max(y, self.slot[1] - 2)                                 # (the list doesn't jump up under your mouse)
        c.coords(box, 1, 1, w - 2, y + 2)
        self.slot = (0, y + 2)
        y = self.top = self.text(12 * u, y + 14 * u, "Up next", w, self.muted, 9, True) + 2 * u
        gap = lambda y: c.create_rectangle(4 * u, y + 2, w - 4 * u, y + g["h"] - 2, outline=ACCENT, dash=(4, 3)) and y + g["h"]      # noqa: E731
        drop = lifted is not None and g["to"] != SLOT
        for n, t in enumerate(t for t in nxt if t["id"] != lifted):
            if drop and g["to"] == t["id"]:
                y = gap(y)
            elif n:
                c.create_line(12 * u, y, w - 12 * u, y, fill=LINE, tags="line")
            y = self.row(t, y, "next", shift(t))
        if drop and g["to"] is None:
            y = gap(y)
        if not nxt:
            y = self.text(12 * u, y + 4 * u, "Nothing else is waiting." if f["tasks"] else "The list is empty.", w, self.muted, 9) + 6 * u
        if over:
            c.create_line(12 * u, y, w - 12 * u, y, fill=LINE)
            y0, y = y, self.text(12 * u, y + 8 * u, f"{'▾' if self.unfold else '▸'}  Finished ({len(over)})", w, self.fg, 10, True) + 8 * u
            self.hot.append((0, y0, w, y, self.fold))
            for t in over if self.unfold else ():
                if t["id"] != lifted:
                    y = self.row(t, y, "over", shift(t))
        c.tag_raise("line")
        c.configure(scrollregion=(0, 0, w, max(y + 6 * u, c.winfo_height())))
        if lifted is not None:
            self.ghost()

    def ghost(self):
        g = self.grab
        self.c.delete("ghost")
        t = next(t for t in self.f["tasks"] if t["id"] == g["id"])
        self.row(t, g["y"] - g["dy"], "next", ghost=True)
        g["drawn"] = g["y"]

    # ---------------------------------------------------------------- the mouse and the keyboard
    def press(self, e):
        self.c.focus_set()
        x, y = self.c.canvasx(e.x), self.c.canvasy(e.y)
        do = self.under(x, y)
        if self.swiped is not None and not (do and self.at(y) and self.at(y)[2] == self.swiped):       # a click elsewhere only closes it
            self.swiped = None
            return self.draw()
        r = self.at(y)
        if do:
            return do()
        if r:
            self.grab = {"id": r[2], "x": x, "y": y, "y0": y, "sy": e.y, "dy": y - r[0], "h": min(r[1] - r[0], 60 * self.u), "dx": 0.0, "mode": "", "from": r[3], "grip": r[4], "to": SLOT, "drawn": y}

    def motion(self, e):
        g = self.grab
        if not g:
            return
        x, y, u = self.c.canvasx(e.x), self.c.canvasy(e.y), self.u
        dx, dy = x - g["x"], y - g["y0"]
        g["y"], g["sy"] = y, e.y
        if not g["mode"]:
            if max(abs(dx), abs(dy)) < 6 * u or not g["grip"]:
                return
            self.open = None
            g["mode"] = "swipe" if dx < -abs(dy) else "drag"
            if g["mode"] == "drag":
                self.aim()
                self.draw()
                self.c.after(30, self.edge)
        if g["mode"] == "swipe":
            g["dx"] = max(-116 * u, min(0.0, dx))
            return self.draw()
        self.follow()

    def follow(self):
        g = self.grab
        was = g["to"]
        self.aim()
        if g["to"] != was:
            return self.draw()
        self.c.move("ghost", 0, g["y"] - g["drawn"])
        g["drawn"] = g["y"]

    def aim(self):
        """Where the dragged task would land: the slot, above a task (its id), or at the bottom (None)."""
        g = self.grab
        if g["y"] < self.slot[1] + 4 * self.u:
            g["to"] = SLOT
        else:
            rows = [r for r in self.rows if r[3] == "next" and r[2] != g["id"]]
            j = next((n for n, r in enumerate(rows) if g["y"] < (r[0] + r[1]) / 2), len(rows))
            if g["from"] == SLOT and not j:                              # the first one is about to move up: next = below it
                j = 1
            g["to"] = rows[j][2] if j < len(rows) else None

    def edge(self):
        """Scroll while a task is held near the upper or lower edge."""
        g = self.grab
        if not g or g["mode"] != "drag":
            return
        zone, h = 36 * self.u, self.c.winfo_height()
        by = g["sy"] - zone if g["sy"] < zone else g["sy"] - h + zone if g["sy"] > h - zone else 0
        if by:
            was = self.c.canvasy(0)
            self.c.yview_scroll(int(by / 4) or (1 if by > 0 else -1), "units")
            g["y"] += self.c.canvasy(0) - was
            self.follow()
        self.c.after(30, self.edge)

    def release(self, e):
        g, self.grab = self.grab, None
        if not g:
            return
        if not g["mode"]:
            self.open, self.sure = None if self.open == g["id"] else g["id"], None
        elif g["mode"] == "swipe":
            self.swiped = g["id"] if g["dx"] < -46 * self.u else None
        elif any(t["id"] == g["id"] for t in self.f["tasks"]):
            nxt = [t["id"] for t in split(self.f)[2]]
            j = nxt.index(g["id"]) if g["id"] in nxt else None
            same = g["from"] == SLOT and (g["to"] == SLOT or not nxt) or j is not None and g["to"] == (nxt[j + 1] if j + 1 < len(nxt) else None)
            if not same:
                return self.put(g["id"], g["to"])
        self.draw()

    def hover(self, e):
        x, y = self.c.canvasx(e.x), self.c.canvasy(e.y)
        hot = self.under(x, y)
        r = self.at(y)
        self.c.configure(cursor="hand2" if hot else "fleur" if r and r[4] and x > self.c.winfo_width() - 44 * self.u else "hand2" if r else "")

    def escape(self, e=None):
        self.grab = self.swiped = self.open = None
        self.draw()

    def delete_key(self, e=None):
        if self.open is not None and not self.grab:
            self.remove(self.open)

    def step(self, by):
        seen = [r[2] for r in self.rows]
        if seen and not self.grab:
            self.open = seen[max(0, min(len(seen) - 1, seen.index(self.open) + by))] if self.open in seen else seen[0]
            self.sure = None
            self.draw()

    def fold(self):
        self.unfold = not self.unfold
        self.draw()

    # ---------------------------------------------------------------- what you did: shown at once, then done by the helper
    def now(self, f, d):
        self.f, self.open, self.swiped, self.sure = f, None, None, None
        self.draw()
        self.act(d)

    def put(self, i, to):
        self.now(moved(self.f, i, to), {"do": "current", "id": i} if to == SLOT else {"do": "place", "id": i, "before": to})

    def remove(self, i):
        self.now(without(self.f, i), {"do": "remove", "id": i})

    def skip(self):
        self.now(skipped(self.f), {"do": "skip", "id": split(self.f)[1]["id"]})
