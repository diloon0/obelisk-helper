"""The to-do list on the phone and in the window (todotab.py): the star levels and upgrades you want next, in your order of importance, and notes.

It's for planning: nothing on it is farmed by itself. "Farm this" puts what's still missing on the farming list. An item that's
ticked "Buy it for me" is bought by the helper, one level at a time, as soon as there's enough for the next level.

What the helper buys (Dylan, Dec 28): only levels on this list, only ticked ones, and never with something that an item higher
up needs too. Stars can only be spent on their own card, so those are ticked from the start; veins have many uses, and Super
Stars are precious: you tick those yourself. Every check before the one tap is in navigate.Nav.buy. If it isn't certain what a
tap did, or the price isn't what it should be, nothing more is bought until you've had a look (halt).

Upgrades from other menus: anything can be added by hand on the phone, with a name, its menu and what it costs. The helper then
shows how far along it is and can farm for it, but never buys it. To have the helper read (and buy in) one more menu, add an
entry to MENUS: its names, a price book like stargaze.py (pay, price, last, cost, agrees) and how to read it. The phone page draws
whatever is in there.

Everything here runs on the helper's own thread.
"""
import json, os, time
import farming, readers, stargaze as g
from phone_list import Refused

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "data", "todo.json")
MAX_ITEMS, MAX_NOTE, MAX_NAME, MAX_COSTS = 60, 200, 60, 6
AGAIN, LOST = 300.0, 900.0              # s until another try: not enough after all; the card wasn't found
READ_AGAIN = 600.0                      # s at least between two looks at the levels that you didn't ask for
PATIENCE = 90.0                         # s, then a look you asked for is given up
TRIES = 3                               # that often a card may not be found, then it stops trying


class Menu:
    """One menu tab full of upgrades that the helper can read."""

    def __init__(self, title, names, book, read, buy):
        self.title, self.names, self.book, self.read, self.buy = title, list(names), book, read, buy


MENUS = [Menu("Stars", g.STARS, g, lambda nav: nav.read_cards("stars"), lambda nav, name, level: nav.buy(name, level)),
         Menu("Star upgrades", g.UPGRADES, g, lambda nav: nav.read_cards("upgrades"), lambda nav, name, level: nav.buy(name, level))]
MENU = {n: m for m in MENUS for n in m.names}              # every upgrade has a name of its own

# what things cost -> (as shown, its kind and item on the farming list; None = it can't be farmed)
PAID = {**{n: (n + " stars", "star", n) for n in farming.items("star")}, **{n: (n, "vein", n) for n in farming.items("vein")},
        g.SS: (g.SS, None, None), "Gold": ("Gold", "gold", None), "Gems": ("Gems", None, None),
        **{n: (n, None, None) for n in ("Skill Points", "Drone Points", "Item Chests", "Relic Chests", "Mythic Chests", "Divine Chests")},
        **{n + " ores": (n + " ores", "ore", n) for n in farming.items("ore")}, **{n + " bars": (n + " bars", "bar", n) for n in farming.items("bar")}}
PAID_AS = {(k, i): n for n, (_, k, i) in PAID.items() if k}


def what(kind):
    """'Scorpio' -> 'Scorpio stars'."""
    return PAID[kind][0]


def key(kind):
    """How the farming list calls it: star/Scorpio, vein/Cloud Veins; None for Super Stars."""
    _, k, i = PAID[kind]
    return f"{k}/{i or ''}" if k else None


def usable(i):
    """Is this a proper item? (from the file)"""
    if type(i.get("id")) is not int:
        return False
    if "title" in i:
        return isinstance(i["title"], str) and isinstance(i.get("menu"), str) and bool(i.get("costs")) and all(k in PAID and type(v) is int and v > 0 for k, v in i["costs"].items())
    return isinstance(i.get("note"), str) or (i.get("name") in MENU and type(i.get("to")) is int)


class Todo:
    def __init__(self, log=print, path=None, write=True):
        self.log, self.path, self.write = log, path or FILE, write
        self.items, self.cards, self.counts, self.read_t, self.halt = [], {}, {}, 0.0, ""
        self.strange = 0                                     # cards that weren't there when the menus were learned
        self.asked, self.error, self.next, self.lost = 0.0, "", 0.0, 0
        self.load()

    # ---------------------------------------------------------------- kept
    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            items = [i for i in d["items"] if usable(i)]
            cards = {n: c for n, c in d["cards"].items() if n in MENU and type(c.get("level")) is int}
            self.items, self.cards, self.read_t, self.halt = items, cards, float(d["read_t"]), str(d["halt"])
            self.counts = {k: int(v) for k, v in d["counts"].items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            self.log(f"To do: couldn't read the list ({e!r}) - starting with an empty one.")
            try:
                os.replace(self.path, f"{self.path[:-5]}_unreadable_{time.strftime('%Y%m%d_%H%M%S')}.json")
            except OSError:
                pass

    def save(self):
        if not self.write:
            return
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump({k: getattr(self, k) for k in ("items", "cards", "counts", "read_t", "halt")}, f, indent=1)
            os.replace(self.path + ".tmp", self.path)
        except OSError as e:
            self.log(f"To do: couldn't save the list ({e!r}).")

    # ---------------------------------------------------------------- what's known
    def count(self, kind, value):
        """Someone has just read how much of something there is."""
        if value is not None and kind in PAID:
            self.counts[kind] = int(value)

    def count_farm(self, t, value):
        self.count(PAID_AS.get((t["kind"], t.get("item"))), value)

    def count_table(self, tabs):
        """The Resources window, read for the phone."""
        for tab, rows in (tabs or {}).items():
            for n, v in (rows or {}).items():
                for name, s in zip((n,) if tab in ("star", "bag") else (n + " ores", n + " bars"), v):
                    self.count(name, readers.number(s))

    def card(self, name, c):
        """A card as it was just read."""
        if c["level"] is None or c["most"] is None:
            return
        self.cards[name] = {"level": c["level"], "most": c["most"], "price": c["price"]}
        self.count(MENU[name].book.pay(name, c["level"] + 1), c["have"])

    def step_of(self, name):
        """The next level of a star or upgrade -> (level, paid with, price), or None if that's not known or it's at its highest."""
        c, book = self.cards.get(name), MENU[name].book
        if not c or c["level"] >= book.last(name, c["most"]):
            return None
        lv = c["level"] + 1
        return lv, book.pay(name, lv), c["price"] or book.price(name, lv)

    def costs(self, i):
        """What an item still costs -> {kind: amount}; {} = it's done; None = its level isn't known yet, or it's a note."""
        if "costs" in i:
            return i["costs"]
        c = self.cards.get(i.get("name"))
        return None if not c else MENU[i["name"]].book.cost(i["name"], c["level"], i["to"], c["price"]) if i["to"] > c["level"] else {}

    def due(self):
        """The level to buy now -> (item, level, kind, price) or None. The first item that needs a kind has it for itself."""
        if self.halt:
            return None
        taken = set()
        for i in self.items:
            need = self.costs(i)
            if not need:
                continue
            if "name" not in i:                          # added by hand: you buy it, but it keeps what it needs
                taken.update(need)
                continue
            lv, kind, price = self.step_of(i["name"]) or (0, None, 0)
            if i.get("buy") and kind and kind not in taken and self.counts.get(kind, 0) >= price:
                return i, lv, kind, price
            taken.update(need)
        return None

    # ---------------------------------------------------------------- in the game
    def wants(self, now, used):
        """Is there something to do in the Stargazing menu? `used`: when you were last in the game (you may have bought something)."""
        if self.asked:
            return "read"
        if now < self.next:
            return None
        if any("name" in i for i in self.items) and now > self.read_t + READ_AGAIN and (used > self.read_t or not self.read_t or not self.cards):
            return "read"
        return "buy" if self.due() else None

    def step(self, now, nav, farm):
        """One errand: read all the levels, or buy one level. Leaves the menu closed."""
        job = self.wants(now, farm.used)
        try:
            if job == "read":
                self.read(now, nav)
            elif job == "buy":
                self.buy(now, nav, farm, *self.due())
        finally:
            self.save()                                    # first: closing the menu stops if you've come into the game
            nav.home()

    def read(self, now, nav):
        asked, self.asked, self.error = self.asked, 0.0, ""
        got, self.strange = [m.read(nav) for m in MENUS], 0
        for cs in got:
            for n, c in (cs or {}).items():
                if n in MENU:
                    self.card(n, c)
                else:
                    self.strange += 1
        if all(got):
            self.read_t, self.lost = now, 0
            self.log("To do: read the levels of all stars and upgrades." + (f" {self.strange} new one(s) the helper doesn't know yet." if self.strange else ""))
        else:
            self.next = now + LOST
            self.error = "Couldn't read the Stargazing menu. Please try again." if asked else ""

    def buy(self, now, nav, farm, i, lv, kind, price):
        name = i["name"]
        got, c = MENU[name].buy(nav, name, lv)
        if c:
            self.card(name, c)
        if got == "bought":
            self.lost = 0
            if c["have"] is None or MENU[name].book.pay(name, lv + 1) != kind:         # (else its card has just shown what's left)
                self.counts[kind] = max(0, self.counts.get(kind, 0) - c["paid"])
            farm.bought(key(kind), c["paid"], now)
            self.log(f"To do: bought {name} level {lv} for {c['paid']:,} {what(kind)}" + (". That's the level you wanted." if lv >= i["to"] else f", {i['to'] - lv} more to go."))
        elif got == "short":
            self.next = now + AGAIN
        elif got == "lost":
            self.lost += 1
            self.next = now + LOST
            if self.lost >= TRIES:
                self.stop_buying(f"The helper couldn't find the card of {name}.")
        elif got == "price":
            self.stop_buying(f"{name} level {lv} costs {c['price']:,} in the game, but {MENU[name].book.price(name, lv):,} was expected.")
        elif got == "unsure":
            self.stop_buying(f"The helper tapped the button of {name}, but couldn't see that it got to level {lv}.")

    def stop_buying(self, why):
        self.halt = why
        self.log(f"To do: {why} Nothing more is bought until you've had a look.")

    # ---------------------------------------------------------------- for the phone
    def view(self, farm=None):
        def row(name):
            c, s = self.cards.get(name), self.step_of(name)
            return {"name": name, "level": c and c["level"], "most": c and MENU[name].book.last(name, c["most"]), "full": bool(c and c["level"] >= c["most"]),
                    "next": s and {"what": what(s[1]), "price": s[2], "have": self.counts.get(s[1])}}
        items, due = [], self.due()
        for i in self.items:
            need = self.costs(i)
            it = {"id": i["id"], "costs": [{"key": k, "what": what(k), "cost": v, "have": self.counts.get(k), "farm": bool(key(k))} for k, v in (need or {}).items()]}
            if "name" in i:
                r = row(i["name"])
                it.update({k: r[k] for k in ("name", "level", "most")}, to=i["to"], buy=bool(i.get("buy")), done=need == {}, due=bool(due and due[0] is i))
            else:
                it.update({k: i[k] for k in ("title", "menu", "note") if k in i})
            items.append(it)
        return {"items": items, "menus": [{"title": m.title, "rows": [row(n) for n in m.names]} for m in MENUS], "at": self.read_t,
                "asked": bool(self.asked), "error": self.error, "halt": self.halt, "strange": self.strange}

    def choices(self):
        """What an upgrade added by hand can cost."""
        return {"paid": [[k, v[0]] for k, v in PAID.items()]}

    def by_hand(self, d):
        """An upgrade from any menu, as typed on the phone -> its fields."""
        text = lambda k: " ".join(d[k].split())[:MAX_NAME] if isinstance(d.get(k), str) else ""      # noqa: E731
        costs, rows = {}, d.get("costs")
        if not text("title"):
            raise Refused("Give it a name first.")
        if not isinstance(rows, list) or not 0 < len(rows) <= MAX_COSTS:
            raise Refused("Say what it costs.")
        for r in rows:
            if not (isinstance(r, list) and len(r) == 2 and isinstance(r[0], str) and r[0] in PAID):
                raise Refused("Choose what it's paid with.")
            n = farming.parse(r[1]) if isinstance(r[1], (str, int)) and type(r[1]) is not bool else None
            if not n:
                raise Refused("The cost must be a number, like 5000, 200m or 1.5b.")
            costs[r[0]] = costs.get(r[0], 0) + n
        return {"title": text("title"), "menu": text("menu"), "costs": costs}

    def find(self, d):
        n = next((n for n, i in enumerate(self.items) if i["id"] == d.get("id")), None) if type(d.get("id")) is int else None
        if n is None:
            raise Refused("That item isn't on the list any more.")
        return n

    def level(self, name, to):
        c = self.cards.get(name)
        if not c:
            raise Refused(f"The level of {name} isn't known yet. Tap \"Read my levels\" first.")
        last = MENU[name].book.last(name, c["most"])
        if type(to) is not int or not c["level"] < to <= last:
            raise Refused(f"{name} is at level {c['level']}, and can go up to {last}.")
        return to

    by = "from the phone"

    def apply(self, farm, d, by="from the phone"):
        """Do what the phone or the window asked. -> one line about it. Raises Refused."""
        self.by = by
        do = d.get("do")
        if do == "read":
            self.asked, self.error = self.asked or time.time(), ""
            return "The helper reads your levels as soon as it has a moment."
        if do == "resume":
            self.halt, self.lost, self.next, self.read_t = "", 0, 0.0, 0.0        # (a fresh look at the levels comes first)
            self.asked = self.asked or time.time()
            said = "Buying goes on."
        elif do == "add":
            if len(self.items) >= MAX_ITEMS:
                raise Refused("The to-do list is full.")
            new, note = {"id": max((i["id"] for i in self.items), default=0) + 1}, d.get("note")
            if note is not None:
                note = " ".join(note.split())[:MAX_NOTE] if isinstance(note, str) else ""
                if not note:
                    raise Refused("Write something first.")
                self.items.append({**new, "note": note})
                said = "Added your note."
            elif "title" in d:
                self.items.append({**new, **self.by_hand(d)})
                said = f"{self.items[-1]['title']} is on your list."
            else:
                name = d.get("name")
                if not isinstance(name, str) or name not in MENU:
                    raise Refused("The helper doesn't know that upgrade.")
                old = next((i for i in self.items if i.get("name") == name), None)
                if old:
                    old["to"] = self.level(name, max(old["to"], self.cards[name]["level"]) + 1 if name in self.cards else 0)
                else:
                    to = self.level(name, self.cards[name]["level"] + 1 if name in self.cards else 0)
                    self.items.append({**new, "name": name, "to": to, "buy": name in g.STARS})
                    old = self.items[-1]
                said = f"{name} to level {old['to']} is on your list." + self.farm_goal(farm, old)
        elif do == "farm":
            said = self.farm_it(farm, self.items[self.find(d)], d.get("where") == "next")
        elif do == "edit":
            n = self.find(d)
            if "title" not in self.items[n]:
                raise Refused("That can't be changed this way.")
            self.items[n] = {"id": self.items[n]["id"], **self.by_hand(d)}
            said = f"Changed {self.items[n]['title']}." + self.farm_goal(farm, self.items[n])
        elif do in ("remove", "up", "down", "top", "to", "buy"):
            n = self.find(d)
            i = self.items[n]
            name = i.get("name") or i.get("title") or "your note"
            if do == "remove":
                del self.items[n]
                said = f"Removed {name}."
            elif do in ("up", "down", "top"):
                to = {"up": n - 1, "down": n + 1, "top": 0}[do]
                if not 0 <= to < len(self.items) or to == n:
                    raise Refused("It can't go any further that way.")
                self.items.insert(to, self.items.pop(n))
                said = f"Moved {name}."
            elif "name" not in i:
                raise Refused("The helper can't do that for this one.")
            elif do == "to":
                i["to"] = self.level(name, d.get("to"))
                said = f"{name}: to level {i['to']}." + self.farm_goal(farm, i)
            else:
                if type(d.get("on")) is not bool:
                    raise Refused("That didn't say on or off.")
                i["buy"] = d["on"]
                said = f"The helper {'buys' if i['buy'] else 'does not buy'} {name}."
        else:
            raise Refused("The helper doesn't know that button.")
        self.save()
        return said

    def goal(self, kind):
        """How much of something everything on the list still costs together. (Each star's levels are paid with its own stars.)"""
        return sum((self.costs(i) or {}).get(kind, 0) for i in self.items)

    def farm_task(self, farm, kind):
        """Where the farming list has a "reach" task for this, from the current one on, or None."""
        _, k, item = PAID[kind]
        return None if farm.finished else next((n for n in range(farm.at, len(farm.tasks)) if (
            farm.tasks[n]["kind"], farm.tasks[n]["item"], farm.tasks[n].get("count")) == (k, item, "total")), None)

    def farm_goal(self, farm, i):
        """You changed what an item is for: a farming task for it gets the new goal. -> what to add to the answer"""
        said = ""
        for k in self.costs(i) or {}:
            n, v = self.farm_task(farm, k), self.goal(k)
            if n is not None and farm.tasks[n]["goal"] != v:
                old = farm.tasks[n]
                farm.set_tasks([{**t, "goal": v} if t is old else t for t in farm.tasks])
                said += f" Farming goal: {v:,} {what(k)}."
                self.log(f"To do: {self.by}: changed \"{farming.title(old)}\" to \"{farming.title(farm.tasks[n])}\".")
        return said

    def farm_it(self, farm, i, first):
        """Put what an item still needs on the farming list."""
        need = self.costs(i)
        if need is None:
            raise Refused("There's nothing to farm for that.")
        lack = {k: v for k, v in need.items() if self.counts.get(k, 0) < v}
        if not lack:
            raise Refused("You already have enough for that.")
        lack = {k: v for k, v in lack.items() if key(k)}
        if not lack:
            raise Refused("What's still missing can't be farmed on its own." + (" Super Stars come along while any stars are farmed." if g.SS in need else ""))
        ts, new, said = list(farm.tasks), [], []
        for k in lack:
            (_, kind, item), v = PAID[k], self.goal(k)
            t = {"kind": kind, "item": item, "goal": v, "count": "total", "floor": None,
                 "bombing": "auto" if kind == "vein" else "none", "bomb": "veinmorpher" if kind == "vein" else None}
            old = self.farm_task(farm, k)
            if old is None:
                new.append(t)
                said.append(f"added \"{farming.title(t)}\"")
            elif ts[old]["goal"] == v:
                said.append(f"\"{farming.title(ts[old])}\" is already on it")
            else:
                ts[old] = {**ts[old], "goal": v}
                said.append(f"changed it to \"{farming.title(ts[old])}\"")
        if len(ts) + len(new) > 50:
            raise Refused("The farming list is full (50 tasks).")
        at = farm.at + 1 if first and ts and not farm.finished else len(ts)
        farm.set_tasks(ts[:at] + new + ts[at:])
        text = "Farming list: " + ", ".join(said) + "."
        self.log(f"To do: {self.by}: {text}")
        return text
