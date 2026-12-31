"""Getting around the game's menus as fast as the game itself allows.

One rule for every tap, the floor bomber's rapid-fire recipe: the button's own fingerprint must match in
its remembered spot, then tap, then look at every new frame until the expected screen's fingerprint
matches. No searching, no fixed waits; a frame that proves one step also clears the next step's button.
Every step is timed silently (steps.py).
"""
import time
import event_collector as ec
import bombs, menus, readers, stargaze, steps

RETRY = 0.7            # s without any sign of the new screen before the tap is repeated
TRIES = 3
FIRST_TAB = {"drones": "drones_", "pets": "pets_", "construct": "construct_", "stargazing": "stargazing_",
             "archaeology": "archaeology_"}       # menus that open on the tab they were last left on


def alike(a, b):
    """Two looks at a Resources tab: the same rows, and most of the numbers (nearly) the same?"""
    if not a or list(a) != list(b):
        return False
    pairs = [(readers.number(x), readers.number(y)) for n in a for x, y in zip(a[n], b[n])]
    return sum(x == y or (None not in (x, y) and abs(x - y) <= .05 * max(x, y)) for x, y in pairs) >= .8 * len(pairs)


class Stop(Exception):
    """You started using the game: leave everything as it is."""


class Nav:
    def __init__(self, ptr, top, L, stop=lambda: False, procedure="", meanwhile=lambda: None):
        self.ptr, self.top, self.L, self.stop, self.procedure = ptr, top, L, stop, procedure
        self.meanwhile = meanwhile         # called between two looks at the Stargazing cards: catches stars (app.todo_step)
        self.lost = False                  # a screen stayed unclear: this errand won't wait for one again
        self.unknown = False               # the last look didn't tell where the game is
        self.wont_close = False                  # a menu wouldn't close: its X did nothing (Dec 28: for 7 minutes)

    def see(self, prints):
        """Scores of several fingerprints on one and the same new frame. -> list (0 when unseen)."""
        prints = [p.at(self.L) for p in prints]
        got = ec.look(self.top, lambda im: [p.score(im, self.L) for p in prints], [p.box for p in prints])
        return got or [0.0] * len(prints)

    def names(self, screen):
        pre = FIRST_TAB.get(screen)
        return [n for n in menus.SCREENS if n.startswith(pre)] if pre else [screen]

    def where(self, patience=1.0):
        """The screen showing ('home' = the plain mining screen). An unclear look (a menu still sliding, a
        tooltip) is followed by the next frame, for `patience` s at most; then None."""
        t0, looks = time.perf_counter(), 0
        while True:
            looks += 1
            w = self.where_now()
            if w or time.perf_counter() - t0 > (0.1 if self.lost else patience):
                if not w and not self.lost:
                    self.lost = True
                    steps.picture(self.top, "unclear")
                self.unknown = not w
                if looks > 1:
                    steps.record(self.procedure, "unclear screen", bool(w), looks, 0, 1e3 * (time.perf_counter() - t0), looks, w or "")
                return w
            if self.stop():
                raise Stop

    def where_now(self):
        """The screen on the next frame, or None if that look is unclear."""
        ns = [n for n in menus.SCREENS if n != "mine"]
        sc = self.see([menus.SCREENS[n] for n in ns] + [menus.SCREENS["mine"]])
        over = [n for n in ns if n.startswith(("floors", "resources"))]
        best = max(range(len(ns)), key=lambda i: (sc[i] >= menus.SURE and ns[i] in over, sc[i]))
        if sc[best] < menus.SCREENS[ns[best]].sure or (ns[best] == "home" and sc[-1] < menus.SCREENS["mine"].sure):
            return None
        return ns[best]

    def tap(self, button, expect, step=None):
        """Tap `button` and wait for one of the screens `expect` (a name or list). -> the screen seen, or None."""
        t0 = time.perf_counter()
        expect = [expect] if isinstance(expect, str) else list(expect)
        spot, fp = menus.BUTTONS[button]
        want = [menus.SCREENS[n] for n in expect]
        if "home" in expect:
            want.append(menus.SCREENS["mine"])
        x, y = self.L.pt(*spot)
        looks, first = 0, None
        for tries in range(1, TRIES + 1):
            ready = False
            while time.perf_counter() - t0 < 3.0 * tries:      # the button must be there, whole, first
                if self.stop():
                    raise Stop
                looks += 1
                sc = self.see([fp] + want)
                hit = [n for n, v in zip(expect, sc[1:]) if v >= menus.SCREENS[n].sure
                       and (n != "home" or sc[-1] >= menus.SCREENS["mine"].sure)]
                if hit and sc[0] < menus.SURE:             # it got there by itself (a list that closes on its own)
                    steps.record(self.procedure, step or button, True, tries - 1, 0, 1e3 * (time.perf_counter() - t0), looks,
                                 hit[0] + " by itself")
                    return hit[0]
                if sc[0] >= menus.SURE:
                    ready = True
                    break
            if not ready:
                break
            first = first or time.perf_counter()
            tap = time.perf_counter()
            self.ptr.tap(x, y)
            while time.perf_counter() - tap < RETRY:
                if self.stop():
                    raise Stop
                looks += 1
                sc = self.see(want)
                hit = [n for n, v in zip(expect, sc) if v >= menus.SCREENS[n].sure and (n != "home" or sc[-1] >= menus.SCREENS["mine"].sure)]
                if hit:
                    now = time.perf_counter()
                    steps.record(self.procedure, step or button, True, tries, 1e3 * (first - t0), 1e3 * (now - tap), looks, hit[0])
                    return hit[0]
        if first is None:
            steps.picture(self.top, "no_button")       # (Dec 24: the X of Contracts wasn't recognised for 9 s, once)
        steps.record(self.procedure, step or button, False, tries, 1e3 * ((first or time.perf_counter()) - t0), 0, looks,
                     "button not there" if first is None else "no result")
        return None

    def home(self):
        """Close whatever is open. -> True on the plain mining screen."""
        done = self._home()
        self.wont_close = not done and not self.unknown
        return done

    def _home(self):
        for _ in range(3):
            w = self.where()
            if w == "home":
                time.sleep(0.03)                     # sure? (Dec 26: one wrong look, and the Resources window stayed open)
                if self.where() == "home":
                    return True
                steps.record(self.procedure, "home after all?", False, 1, 0, 0, 2)
                continue
            if w is None:                            # a popup or something unknown: nothing to tap, except the
                if (self.see([menus.BUTTONS["menu_x"][1]])[0] >= menus.SURE      # X that closes every menu (one that's
                        and self.tap("menu_x", "home", "close unknown menu")):   # scrolled down shows nothing else known)
                    self.lost = self.unknown = False
                    return True
                continue
            x = "floors_x" if w.startswith("floors") else "resources_x" if w.startswith("resources") else "menu_x"
            if self.tap(x, "home", "close " + w.split("_")[0]):
                return True
        return False

    def go_to(self, screen):
        """Open a Main menu screen, the floor list or the Resources window, from anywhere. -> its name or None."""
        w = self.where()
        ns = self.names(screen)
        if w in ns:
            return w
        if screen in ("floors", "resources"):
            ns = [n for n in menus.SCREENS if n.startswith(screen)]
            if w in ns:
                return w
        if w != "home" and not self.home():
            return None
        return self.tap(screen, ns, "open " + screen)

    # ------------------------------------------------------------ errands
    def read(self, fn, boxes, tries=4, keep=True):
        """fn(img, L) on the live screen, looking only at `boxes` (reference px), until two looks in a row
        agree on something other than None. -> that answer, or None (unreadable: never a guess)."""
        px = [self.L.box(b) for b in boxes]
        last = None
        for _ in range(tries):
            v = ec.look(self.top, lambda im: fn(im, self.L), px)
            if v is not None and v == last:
                return v
            last = v
        if keep:
            steps.picture(self.top, "unreadable")
        return None

    SETTLE = 0.15          # s

    def settled(self, fn, boxes, patience=2.0):
        """Like read(), for a page that's still being drawn: the answer once it has stayed the same for SETTLE s.
        (Dec 24: for up to 0.05 s after a floor list page opens, its stars are missing, or still the other page's.)"""
        px = [self.L.box(b) for b in boxes]
        t0 = since = time.perf_counter()
        last = None
        while (now := time.perf_counter()) - t0 < patience:
            if self.stop():
                raise Stop
            v = ec.look(self.top, lambda im: fn(im, self.L), px)
            if v is None or v != last:
                last, since = v, now
            elif now - since >= self.SETTLE:
                return v
        steps.picture(self.top, "unreadable")
        return None

    TABS = {"bag": ("res_bag", "resources"), "w1": ("res_w1", "resources_w1"), "w2": ("res_w2", "resources_w2"),
            "star": ("res_star", "resources_star")}

    def resource(self, tab, name, kind="ore"):
        """How much of a resource you have, from the Resources window (left open: close with home())."""
        button, screen = self.TABS[tab]
        at = self.go_to("resources")
        if at and at != screen:
            at = self.tap(button, screen, "resources tab")
        if not at:
            return None
        row = (readers.STARS if tab == "star" else readers.VEINS if tab == "bag" else readers.ORES[int(tab[1])]).index(name)
        box = readers.row_box(row, "bag" if tab == "bag" else "ore" if tab == "star" else kind)
        return self.read(lambda im, L: readers.number(readers.text(im, L, box)), [box])

    def table(self, tab, patience=3.0):
        """All of a Resources tab (left open: close with home()) -> {name: ["17.44m", ...]} or None. A text that stays
        unclear is None. Counts go up while you look, so two looks SETTLE s apart must only nearly agree - but the
        other tab's rows, still drawn for a moment, never do."""
        button, screen = self.TABS[tab]
        at = self.go_to("resources")
        if at and at != screen:
            at = self.tap(button, screen, "resources tab")
        if at != screen:
            return None
        n, kinds = len(readers.row_names(tab)), readers.row_kinds(tab)
        a, b = readers.row_box(0, kinds[0]), readers.row_box(n - 1, kinds[-1])
        box = self.L.box((a[0], a[1], b[2], b[3]))
        t0, last, since = time.perf_counter(), None, 0.0
        while (now := time.perf_counter()) - t0 < patience:
            if self.stop():
                raise Stop
            v = ec.look(self.top, lambda im: readers.rows(im, self.L, tab), [box])
            if not v or not alike(last, v):
                last, since = v, now
            elif now - since >= self.SETTLE:
                last = v
                if not any(None in r for r in v.values()):
                    return v
        steps.picture(self.top, "unreadable")
        return last if last and now - since >= self.SETTLE else None

    FLOOR_LIST = (*readers.S(224, 104), *readers.S(660, 726))

    def floor(self, go=None):
        """The floor the mine is on, from the floor list; with `go`, travel there first if it isn't.
        The floor's button is only tapped while it's red (another floor). -> the floor, 0 if `go` is locked, or None."""
        at = self.go_to("floors")
        if not at:
            return None
        world = 1 if at == "floors_w1" else 2
        page = readers.world_of(go) if go else world
        for turn in range(4):
            if world != page:
                at = self.tap(f"world{page}", "floors_w1" if page == 1 else "floors", "floor list page")
                if not at:
                    return None
                world = page
            if go is None:                                    # (settled: a page just opened is still being drawn)
                now = self.settled(lambda im, L: readers.floor_on_page(im, L, world), [self.FLOOR_LIST])
                if now != 0:
                    return now
                page = 3 - world                              # not on this page: look at the other one
                continue
            break
        else:
            return None
        t0 = time.perf_counter()
        def state(im, L):
            st, last = readers.floor_state(im, L, go), readers.last_floor(im, L, page)
            return st or ("locked" if last is not None and last < go else None)

        st = self.settled(state, [self.FLOOR_LIST])
        if st != "other":
            return {"here": go, "locked": 0}.get(st)
        x, y = self.L.pt(*readers.floor_spot(go))
        looks = 0
        for tries in range(1, TRIES + 1):
            if self.stop():
                raise Stop
            tap = time.perf_counter()
            self.ptr.tap(x, y)
            while time.perf_counter() - tap < RETRY:
                looks += 1
                here, plain = ec.look(self.top, lambda im: (readers.floor_state(im, self.L, go),
                                   all(menus.SCREENS[k].ok(im, self.L) for k in ("home", "mine"))),
                                   [self.L.box(self.FLOOR_LIST), menus.SCREENS["home"].at(self.L).box,
                                    menus.SCREENS["mine"].at(self.L).box]) or (None, False)
                if here == "here" or plain:        # its button turned green, or the list closed itself
                    now = time.perf_counter()
                    steps.record(self.procedure, "travel", True, tries, 1e3 * (tap - t0), 1e3 * (now - tap), looks,
                                 "green" if here == "here" else "list closed")
                    while not plain and time.perf_counter() - now < 1.0:     # the list now closes by itself
                        if self.stop():
                            raise Stop
                        plain = self.where_now() == "home"
                    steps.record(self.procedure, "list closes", plain, 1, 0, 1e3 * (time.perf_counter() - now), 0)
                    return go
        steps.record(self.procedure, "travel", False, tries, 0, 0, looks, f"floor {go}")
        return None

    def press(self, step, spot, boxes, ready, done, most=TRIES):
        """Tap `spot` once ready(img, L) is true, then look at every new frame until done(img, L) is.
        Both look only at `boxes` (reference px). For switches, whose two looks are read rather than
        recognised as a screen. -> True if it worked. Repeats only while the button still shows as untouched."""
        t0 = time.perf_counter()
        px = [self.L.box(b) for b in boxes]
        x, y = self.L.pt(*spot)
        looks, first = 0, None
        for tries in range(1, most + 1):
            ok, end = False, time.perf_counter() + 1.5
            while not ok and time.perf_counter() < end:
                if self.stop():
                    raise Stop
                looks += 1
                ok = bool(ec.look(self.top, lambda im: ready(im, self.L), px))
            if not ok:
                break
            tap = time.perf_counter()
            first = first or tap
            self.ptr.tap(x, y)
            while time.perf_counter() - tap < RETRY:
                if self.stop():
                    raise Stop
                looks += 1
                if ec.look(self.top, lambda im: done(im, self.L), px):
                    now = time.perf_counter()
                    steps.record(self.procedure, step, True, tries, 1e3 * (first - t0), 1e3 * (now - tap), looks)
                    return True
        steps.record(self.procedure, step, False, tries, 1e3 * ((first or time.perf_counter()) - t0), 0, looks,
                     "button not there" if first is None else "no result")
        return False

    BOMB_PANEL = (*readers.S(250, 545), *readers.S(620, 775))      # autobomb box, bomb grid, selected bomb

    BOMB_POT = (798.6, 888.2)          # the button that opens and closes the mine's bomb menu

    def open_bombs(self):
        """The switches below are all in the mine's bomb menu, which is closed whenever the game has just been started
        (Dec 28: two tasks were given up on). -> True if it was closed and has been opened; False: it wasn't closed, or no luck."""
        state, box = lambda im, L: bombs.menu_button(im, L)[1], [bombs.MENU_BTN_AREA]
        return (self.read(state, box, keep=False) == "closed"
                and self.press("open bomb menu", self.BOMB_POT, box + [self.DRONE_BOX], lambda im, L: state(im, L) == "closed",
                               lambda im, L: state(im, L) == "open" and readers.drone_mode(im, L) is not None))

    def select_any(self):
        """After a start of the game no bomb is selected either, and then the autobomb's box is missing. Selecting one
        brings it back, and fires nothing. -> True if that was it, and it's back."""
        def none(im, L):
            return (bombs.menu_button(im, L)[1] == "open" and readers.autobomb_on(im, L) is None
                    and readers.bomb_at(im, L, readers.BOMB_SHOWN) is None and readers.bomb_in_slot(im, L, "veinmorpher"))
        p = [bombs.MENU_BTN_AREA, self.BOMB_PANEL]
        return bool(self.read(none, p, keep=False)
                    and self.press("select a bomb", readers.BOMB_SLOTS["veinmorpher"], p, none,
                                   lambda im, L: readers.autobomb_on(im, L) is not None))

    def switch(self, fn, boxes):
        """read() for something in the bomb menu, which is opened first if that's why it can't be read."""
        v = self.read(fn, boxes, keep=False)
        if v is None:
            self.open_bombs()
            v = self.read(fn, boxes)
        return v

    def bombs(self):
        """-> (autobomb on?, cherries saved?, bomb in its box, selected bomb) from the mine, or None."""
        def look(im, L):
            on, cherry = readers.autobomb_on(im, L), readers.cherry_saved(im, L)
            if on is None or cherry is None:
                return None
            return (on, cherry, readers.bomb_at(im, L, readers.BOMB_AUTO) if on else None,
                    readers.bomb_at(im, L, readers.BOMB_SHOWN))
        got = self.switch(look, [self.BOMB_PANEL])
        if got is None and self.select_any():
            got = self.read(look, [self.BOMB_PANEL])
        end = time.perf_counter() + 3.0            # the game's "Auto-Bomb" tooltip covers the box for a moment
        while True:
            got = got or self.read(look, [self.BOMB_PANEL])
            if (got and (not got[0] or got[2])) or time.perf_counter() > end:
                return got
            got = None
            if self.stop():
                raise Stop

    def stop_autobomb(self):
        p = [self.BOMB_PANEL]
        return self.press("autobomb off", readers.BOMB_SWITCH, p, lambda im, L: readers.autobomb_on(im, L) is True,
                          lambda im, L: readers.autobomb_on(im, L) is False)

    def set_autobomb(self, bomb):
        """Autobomb with `bomb` (a key of readers.BOMB_NAMES), or None for no autobombing.
        It's never left running, nor started, unless the cherry button is confirmed green. -> True if it's as asked."""
        if not self.home():
            return False
        now = self.bombs()
        if now is None:
            return False
        on, cherry, which, shown = now
        if bomb is None:
            return not on or self.stop_autobomb()
        if on and which == bomb and cherry:
            return True
        if on and not self.stop_autobomb():
            return False
        p = [self.BOMB_PANEL]
        if not cherry and not self.press("cherries saved", readers.CHERRY_SWITCH, p,
                                         lambda im, L: readers.cherry_saved(im, L) is False,
                                         lambda im, L: readers.cherry_saved(im, L) is True):
            return False
        if shown != bomb and not self.press("select bomb", readers.BOMB_SLOTS[bomb], p,
                                            lambda im, L: readers.bomb_in_slot(im, L, bomb),
                                            lambda im, L: readers.bomb_at(im, L, readers.BOMB_SHOWN) == bomb):
            return False
        return self.press("autobomb on", readers.BOMB_SWITCH, p,
                          lambda im, L: (readers.autobomb_on(im, L) is False and readers.cherry_saved(im, L) is True
                                         and readers.bomb_at(im, L, readers.BOMB_SHOWN) == bomb),
                          lambda im, L: readers.autobomb_on(im, L) is True)

    DRONE_BOX = (*readers.S(335, 588), *readers.S(495, 616))

    def set_drones(self, mode):
        """What the drones pause on (readers.DRONES). The button steps through the four settings in a fixed
        order: one confirmed step at a time until it's right. -> True if it's as asked."""
        if not self.home():
            return False
        for _ in range(len(readers.DRONES)):
            now = self.switch(readers.drone_mode, [self.DRONE_BOX])
            if now is None or now == mode:
                return now == mode
            new = readers.DRONES[(readers.DRONES.index(now) + 1) % len(readers.DRONES)]
            if not self.press("drone setting", readers.DRONE_SPOT, [self.DRONE_BOX],
                              lambda im, L: readers.drone_mode(im, L) == now, lambda im, L: readers.drone_mode(im, L) == new):
                return False
        return self.read(readers.drone_mode, [self.DRONE_BOX]) == mode

    def set_paused(self, what, want):
        """The drones or the chain bombs (readers.PAUSES) paused altogether, or not. -> True if it's as asked."""
        if not self.home():
            return False
        spot, box = readers.PAUSES[what]
        have = self.switch(lambda im, L: readers.paused(im, L, what), [box])
        if have is None:
            return False
        return have == want or self.press(what + (" paused" if want else " going"), spot, [box],
                                          lambda im, L: readers.paused(im, L, what) is (not want),
                                          lambda im, L: readers.paused(im, L, what) is want)

    def set_floor_auto(self, want):
        """The Auto button under the floor arrows: the mine then goes down by itself, floor by floor, to the deepest unlocked
        one, and on as soon as the next is unlocked. -> True if it's as asked."""
        if not self.home():
            return False
        x, y = readers.FLOOR_AUTO
        mine, b = menus.SCREENS["mine"], [(x - 20, y - 14, x + 20, y + 14)]
        have = self.read(readers.floor_auto, b)
        if have is None:
            return False
        b.append((*mine.xy.min(0), *mine.xy.max(0)))              # in the very frame before the tap, so it can't land elsewhere
        now, new = ("off", "on") if want else ("on", "off")
        return have == new or self.press("floor auto " + new, (x, y), b,
                                         lambda im, L: mine.ok(im, L) and readers.floor_auto(im, L) == now,
                                         lambda im, L: readers.floor_auto(im, L) == new)

    TICK_BOX = (*readers.S(920, 150), *readers.S(960, 192))

    def set_auto_complete(self, want):
        """Contracts' Auto Complete box, ticked or not (Contracts is left open). -> True if it's as asked."""
        if self.go_to("contracts") != "contracts":
            return False
        b = [self.TICK_BOX]
        have = self.read(readers.auto_complete, b)
        if have is None:
            return False
        page = menus.SCREENS["contracts"]                     # in the very frame before the tap, so it can't land elsewhere
        b.append((*page.xy.min(0), *page.xy.max(0)))
        return have == want or self.press("auto complete " + ("on" if want else "off"), readers.AUTO_COMPLETE, b,
                                          lambda im, L: page.ok(im, L) and readers.auto_complete(im, L) is (not want),
                                          lambda im, L: readers.auto_complete(im, L) is want)

    def contract(self):
        """The Contracts menu -> dict(number, auto, points, floor, need, full), or None if the number or the Auto
        Complete box is unreadable. points, floor and need are None when only they are: not every look needs them.
        (After a bombing the game's "Free bomb" line drifts up across the menu and dims it: it gets a moment to pass.)

        Auto Complete only takes the bars at the moment the menu opens (Dec 24: a bar that filled up in the open menu
        stayed full, with a "Complete" button, until the menu was opened again; closed for only 0.1 s wasn't enough). For
        ~0.2 s it then still shows the finished contract with a full bar. `full` in the answer means: the bars weren't
        taken, so close the menu for a moment and look again."""
        page = menus.SCREENS["contracts"].at(self.L)

        def look(im, L):
            n, a = readers.field(im, L, "contract"), readers.auto_complete(im, L)
            if n is None or a is None or not page.ok(im, L):
                return None
            return n, a, readers.field(im, L, "points"), readers.field(im, L, "contract_floor"), readers.contract_full(im, L)

        boxes = [readers.FIELDS[k] for k in ("contract", "points", "contract_floor", "progress")] + [
            self.TICK_BOX, readers.S(1190, 236) + readers.S(1210, 254)]
        px = [self.L.box(b) for b in boxes] + [page.box]
        if self.go_to("contracts") != "contracts":
            return None
        start = t0 = since = time.perf_counter()
        last, top = None, 0
        while (now := time.perf_counter()) - t0 < 2.0 and now - start < 10.0:
            if self.stop():
                raise Stop
            got = ec.look(self.top, lambda im: look(im, self.L), px)
            if got and got[0] > top:                                 # one after the other is being completed: wait for the last
                t0, top = now, got[0]
            if got is None or got != last:
                last, since = got, now
            elif now - since >= (self.SETTLE if got[4] is False and got[2] is not None and got[3] else 0.6):
                bar = self.read(readers.progress, [readers.FIELDS["progress"]], 2, False)      # (0.6: full, but nothing happens)
                return {**dict(zip(("number", "auto", "points", "floor"), got)), "need": bar and bar[1], "full": got[4]}
        steps.picture(self.top, "unreadable")
        return None

    def follow(self, number, floor):
        """Contracts' red up-arrow: to the floor contract `number` needs. Only pressed while the menu shows that very
        contract and floor; the sign with the floor's name over the mine confirms it. No sign (it was there already, or
        the game ignored the tap): the floor list tells, and travels if need be. -> True once the mine is there."""
        spot, fp = menus.BUTTONS["contract_up"]
        page = menus.SCREENS["contracts"]
        boxes = [readers.BANNER, readers.FIELDS["contract"], readers.FIELDS["contract_floor"]] + [
            (*(p.xy.min(0) - 3), *(p.xy.max(0) + 3)) for p in (fp, page)]
        return (self.press("contract up-arrow", spot, boxes,
                           lambda im, L: (fp.ok(im, L) and page.ok(im, L) and readers.field(im, L, "contract") == number
                                          and readers.field(im, L, "contract_floor") == floor),
                           lambda im, L: readers.floor_banner(im, L) == floor, most=1)
                or self.floor(floor) == floor)

    def deepest(self):
        """The deepest floor that's unlocked, or None if the floor list can't be read."""
        at = self.go_to("floors")
        if not at:
            return None
        if at == "floors_w1":
            box = (*(v - 14 for v in readers.WORLD_2), *(v + 14 for v in readers.WORLD_2))
            n, locked = self.settled(lambda im, L: (readers.last_floor(im, L, 1), readers.world_2_locked(im, L)),
                                     [self.FLOOR_LIST, box]) or (None, True)
            if locked or n and n < readers.LAST[1]:               # (world 2 opens after its last floor)
                return n
            if not self.tap("world2", "floors", "floor list page"):
                return None
        n = self.settled(lambda im, L: readers.last_floor(im, L, 2), [self.FLOOR_LIST])
        if n != 0:
            return n
        if not self.tap("world1", "floors_w1", "floor list page"):      # empty after a prestige: it's on the first page
            return None
        return self.settled(lambda im, L: readers.last_floor(im, L, 1), [self.FLOOR_LIST])

    def star_page(self, im, L, world):
        return readers.star_floors(im, L, world), readers.star_covered(im, L, world), readers.last_floor(im, L, world)

    def deduced(self, name, covered, last):
        f = readers.star_deduced(name, covered, last)
        if f is None:
            steps.record(self.procedure, "star overlooked", False, 1, 0, 0, 0, name)
            steps.picture(self.top, "star_overlooked")
        return f or 0

    def stars_now(self):
        """{star: the floor it's on right now} for every floor in the list, or None if it can't be read. The game shows
        nothing of locked floors (after a prestige), nor of the stars on them."""
        at, out, covered, last = self.go_to("floors"), {}, [], None
        if not at:
            return None
        world = 1 if at == "floors_w1" else 2
        for turn in range(2):
            got = self.settled(lambda im, L: self.star_page(im, L, world), [self.FLOOR_LIST])
            if got is None:
                return None
            out.update(got[0])
            covered += got[1]
            last = got[2] if world == 2 else last
            if turn == 0:
                world = 3 - world
                if not self.tap(f"world{world}", "floors_w1" if world == 1 else "floors", "floor list page"):
                    return None
        for name in readers.STAR_AT:
            if name not in out and (f := self.deduced(name, covered, last)):
                out[name] = f
        steps.record(self.procedure, "stars listed", True, 1, 0, 0, 0, " ".join(f"{k}:{v}" for k, v in out.items()))
        return out

    def star_floor(self, name):
        """The floor a star is on right now, 0 if it's on none of them, None if the list can't be read."""
        at, covered, last = self.go_to("floors"), [], None
        if not at:
            return None
        world = 1 if at == "floors_w1" else 2
        for turn in range(2):
            got = self.settled(lambda im, L: self.star_page(im, L, world), [self.FLOOR_LIST])
            if got is None:
                return None
            if name in got[0]:
                return got[0][name]
            covered += got[1]
            last = got[2] if world == 2 else last
            if turn == 0:
                world = 3 - world
                if not self.tap(f"world{world}", "floors_w1" if world == 1 else "floors", "floor list page"):
                    return None
        return self.deduced(name, covered, last)

    def top_bar(self, name):
        """'level' or 'gold', read from the mining screen with nothing opened."""
        return self.read(lambda im, L: readers.field(im, L, name), [readers.FIELDS[name]])

    # ---------------------------------------------------------------- the Stargazing menu
    WHEEL = 5                          # notches per scroll: every card is in view whole at least once
    SEE_CARDS = 2.5                    # s for a view to stop moving
    ORANGE = 0.8                       # s that a button must have been orange before it's confirmed

    def star_tab(self, tab):
        """Open Stargazing on `tab` (stars, upgrades). -> did it work?"""
        screen = "stargazing_" + tab
        at = self.go_to("stargazing")
        if at and at != screen:
            at = self.tap("sg_" + tab, screen, "stargazing tab")
        return at == screen

    def scroll(self, notches, tab):
        """The game turns the half of the screen that was tapped last, wherever the wheel is said to be: after a star was caught
        in the mine, the page no longer moves (Dec 31). So the tab that's open anyway is tapped first, which changes nothing."""
        if self.stop():
            raise Stop
        last = getattr(self.ptr, "last", None)
        if last and last[0] < self.L.pt(stargaze.LEFT, 0)[0]:
            if self.see([menus.SCREENS["stargazing_" + tab]])[0] < menus.SURE:
                return                                       # (not that page any more: the next look at the cards tells)
            self.ptr.tap(*self.L.pt(*menus.BUTTONS["sg_" + tab][0]))
            time.sleep(0.15)
            steps.record(self.procedure, "page again", True, 1, 0, 0, 0, tab)
        self.ptr.wheel(*self.L.pt(*stargaze.WHEEL_AT), notches)

    def cards(self, tab):
        """The cards in view, once they've stopped moving. Only the counts may still go up meanwhile. -> list, or None."""
        still = lambda cs: [{k: v for k, v in c.items() if k != "have"} for c in cs]      # noqa: E731
        box, t0, last, since = [self.L.box(stargaze.AREA)], time.perf_counter(), None, 0.0
        while (now := time.perf_counter()) - t0 < self.SEE_CARDS:
            if self.stop():
                raise Stop
            v = ec.look(self.top, lambda im: stargaze.cards(im, self.L, tab), box)
            if v is None or last is None or still(v) != still(last):
                last, since = v, now
            elif now - since >= self.SETTLE:
                return v
            self.meanwhile()                                 # (never from buy()'s own taps on: nothing may come between those)
        steps.picture(self.top, "cards")
        return None

    def views(self, tab):
        """Every view of a tab's cards from its top to the last star or upgrade, one after the other."""
        first = next(n for n, t in stargaze.TAB.items() if t == tab)
        for _ in range(12):
            v = self.cards(tab)
            if v is None:
                return
            if v and v[0]["name"] == first:
                break
            self.scroll(12, tab)
        else:
            return
        same, places = 0, None
        for _ in range(30):                                # to the end of the page, wherever that is: new cards get unlocked
            same = same + 1 if places == [(c["name"], round(c["y"])) for c in v] else 0
            if same > 1:
                return
            places = [(c["name"], round(c["y"])) for c in v]
            if not same:
                yield v
            self.scroll(-self.WHEEL, tab)
            v = self.cards(tab)
            if v is None:
                return

    def read_cards(self, tab):
        """All of a tab's cards (the menu is left open: close it with home()) -> {name: card}, or None if nothing could be read.
        A card nobody has learned yet (newly unlocked) comes as "new 1", with a picture of it for tools_cards.py."""
        t0, out, new = time.perf_counter(), {}, set()
        if not self.star_tab(tab):
            return None
        for v in self.views(tab):
            for c in v:
                if c["name"] is None and None not in (c["level"], c["most"], c["price"]):
                    k = c["level"], c["most"], c["price"]
                    if k not in new:
                        steps.picture(self.top, "new_card")
                    new.add(k)
                old = out.get(c["name"])
                if c["name"] and (not old or None in old.values()):
                    out[c["name"]] = c
        new -= {(c["level"], c["most"], c["price"]) for c in out.values()}       # (one that was read well in another view isn't new)
        for i, k in enumerate(sorted(new), 1):
            out[f"new {i}"] = {"name": None, "level": k[0], "most": k[1], "price": k[2], "have": None}
        steps.record(self.procedure, "read " + tab, bool(out), 1, 0, 1e3 * (time.perf_counter() - t0), 0, f"{len(out)} cards")
        return out or None

    def find_card(self, name):
        """Scroll to a card, until its button is well inside the page (stargaze.REACH). -> the card, or None."""
        tab = stargaze.TAB[name]

        def among(v):
            return next((c for c in v or () if c["name"] == name and None not in (c["level"], c["price"], c["most"])), None)
        c = next(filter(None, map(among, self.views(tab))), None) if self.star_tab(tab) else None
        for _ in range(4):
            if not c:
                return None
            y, (lo, hi) = c["y"] + stargaze.SPOT[tab], stargaze.REACH[tab]
            if lo <= y <= hi:
                return c
            self.scroll(-round((y - (lo + hi) / 2) / stargaze.NOTCH), tab)
            c = among(self.cards(tab))
        steps.picture(self.top, "out_of_reach")
        return None

    def upload(self):
        """Save the game to the cloud: Upload, and once more while it's orange. Only if both saves' play times can be read and
        this computer's isn't the shorter one (a fresh save must never replace yours). Nothing else in there is tapped.
        -> (what happened, the cloud's play time in s, is the game's own auto-save on?): "done"; "closed" = the menu didn't open,
        "unread", "older" = not tapped; "unsure" = tapped, but the cloud's play time didn't change."""
        if self.go_to("cloud") != "cloud":
            return "closed", None, None
        boxes, t0 = list(readers.PLAYED.values()), time.perf_counter()
        red, ask, auto = (menus.BUTTONS[n][1] for n in ("cloud_upload", "cloud_confirm", "cloud_auto"))
        cloud = self.read(lambda im, L: readers.played(im, L, "cloud"), boxes, 12)
        local = self.read(lambda im, L: readers.played(im, L, "local"), boxes, 12)
        if cloud is None or local is None:
            steps.picture(self.top, "cloud_unread")
            return "unread", cloud, None
        ticked = self.see([auto])[0] >= menus.SURE
        if local < cloud:
            return "older", cloud, ticked
        spot, orange, confirmed, tap = self.L.pt(*menus.BUTTONS["cloud_upload"][0]), None, False, None
        while time.perf_counter() - (tap or t0) < (15 if confirmed else 4):
            if self.stop():
                raise Stop
            r, a = self.see([red, ask])
            now = time.perf_counter()
            if tap is None:
                if r >= menus.SURE:
                    self.ptr.tap(*spot)
                    tap = now
            elif not confirmed:
                orange = (orange or now) if a >= menus.SURE else None
                if orange and now - orange > self.ORANGE:
                    self.ptr.tap(*spot)
                    confirmed, tap = True, now
            else:
                new = self.read(lambda im, L: readers.played(im, L, "cloud"), boxes, 3)
                if new is not None and local <= new <= local + 600:
                    steps.record(self.procedure, "upload", True, 1, 1e3 * (now - t0), 1e3 * (time.perf_counter() - tap), 0, "")
                    return "done", new, ticked
        steps.record(self.procedure, "upload", False, 1, 0, 1e3 * (time.perf_counter() - t0), 0, "confirmed" if confirmed else "tapped" if tap else "no button")
        steps.picture(self.top, "upload")
        return "unsure" if confirmed else "closed", cloud, ticked

    def export_stats(self, before, got):
        """The Stats page's "Export Stats To JSON", at the end of the page, and once more while it's orange; nothing else there is
        tapped. before() is called right before that second tap and may refuse; got() -> what the game copied, or None.
        -> "done", or what went wrong (statexport.FAILED)."""
        if not self.home() or self.tap("stats", "stats", "open stats") != "stats":      # (always opened anew: the wheel turns the half
            return "closed"                                                             # of the screen that was tapped last)
        page, (spot, button), t0 = menus.SCREENS["stats"], menus.BUTTONS["stats_export"], time.perf_counter()

        def there():
            return min(self.see([page, button])) >= menus.SURE
        for _ in range(20):                                # the page is about 25 notches long
            if self.stop():
                raise Stop
            if there():
                time.sleep(0.1)                            # still there, so the page has stopped
                if there():
                    break
                continue
            self.ptr.wheel(*self.L.pt(*stargaze.WHEEL_AT), -5)
            time.sleep(0.1)
        else:
            steps.picture(self.top, "no_export_button")
            return "no button"
        ask, orange, confirmed, tap, tries, again = menus.BUTTONS["stats_confirm"][1], None, None, None, 0, False
        while (now := time.perf_counter()) - (confirmed or tap or now) < 4:
            if confirmed:                                  # (goes on if you've just opened the game: your clipboard has to be put back)
                if got():
                    steps.record(self.procedure, "export", True, tries, 1e3 * (tap - t0), 1e3 * (now - confirmed), 0)
                    return "done"
                if not again and now - confirmed > RETRY and not self.stop() and min(self.see([page, ask])) >= menus.SURE:
                    again = True                           # still orange: that tap got lost
                    self.ptr.tap(*self.L.pt(*spot))
                time.sleep(0.03)
                continue
            if self.stop():
                raise Stop
            p, red, asks = self.see([page, button, ask])
            orange = (orange or now) if min(p, asks) >= menus.SURE else None
            if orange and now - orange > self.ORANGE:      # like Upload: it turns orange and wants a second tap
                if not before():
                    return "clipboard"
                self.ptr.tap(*self.L.pt(*spot))
                confirmed = time.perf_counter()
            elif min(p, red) >= menus.SURE and tries < TRIES and (not tap or now - tap > RETRY * tries):
                self.ptr.tap(*self.L.pt(*spot))
                tap, tries = tap or time.perf_counter(), tries + 1
            elif not tap and now - t0 > 15:
                break
        steps.picture(self.top, "export_nothing")
        steps.record(self.procedure, "export", False, tries, 0, 1e3 * (time.perf_counter() - t0), 0, "nothing copied" if confirmed else "never asked")
        return "nothing" if confirmed else "no answer"

    def buy(self, name, level):
        """Buy the one level that takes `name` to `level`. A star's card buys on the first tap, so there's never a second one.
        On the Upgrades tab the button turns orange and waits for a second tap (both seen Dec 28): it gets that one only while
        this very card is orange and still shows the old level and the same price.
        -> (what happened, its card): "bought"; "level", "price", "short", "lost" = not tapped: another level or price than
        expected, not enough, card not found; "unsure" = tapped, but the new level didn't show."""
        c = self.find_card(name)
        if not c:
            return "lost", None
        if c["level"] != level - 1 or level > c["most"]:
            return "level", c
        if not stargaze.agrees(name, level, c["price"]):
            return "price", c
        if not c["lit"]:
            return "short", c
        tab, box, t0 = stargaze.TAB[name], [self.L.box(stargaze.AREA)], time.perf_counter()

        def same(im, asking=False):                        # the very card, still in its place
            return next((d for d in stargaze.cards(im, self.L, tab, asking) if d["name"] == name and abs(d["y"] - c["y"]) < 1.5), None)
        d = ec.look(self.top, same, box)
        if not d or not d["lit"] or (d["level"], d["price"]) != (c["level"], c["price"]):
            return "lost", c
        if self.stop():
            raise Stop
        spot = self.L.pt(stargaze.MIDDLE, c["y"] + stargaze.SPOT[tab])
        self.ptr.tap(*spot)
        tap, good, orange, confirmed = time.perf_counter(), 0, None, tab == "stars"
        while time.perf_counter() - tap < 4:               # (also if you've just opened the game: it must be known what happened)
            d = ec.look(self.top, same, box)
            good = good + 1 if d and d["level"] == level else 0
            if not confirmed and not d:
                q = ec.look(self.top, lambda im: same(im, True), box)
                if not q or (q["level"], q["price"]) != (c["level"], c["price"]):
                    orange = None
                elif orange is None:
                    orange = time.perf_counter()
                elif time.perf_counter() - orange > self.ORANGE:       # (a star's button only flashes, for 0.5 s)
                    if self.stop():
                        raise Stop
                    self.ptr.tap(*spot)
                    confirmed, tap = True, time.perf_counter()
            if good >= 2:
                steps.record(self.procedure, "buy", True, 1, 1e3 * (tap - t0), 1e3 * (time.perf_counter() - tap), 0, f"{name} {level}")
                return "bought", {**d, "paid": c["price"]}
        steps.record(self.procedure, "buy", False, 1, 1e3 * (tap - t0), 4000, 0, f"{name} {level}")
        steps.picture(self.top, "buy")
        return "unsure", c
