"""Getting around the game's menus as fast as the game itself allows.

One rule for every tap, the floor bomber's rapid-fire recipe: the button's own fingerprint must match in
its remembered spot, then tap, then look at every new frame until the expected screen's fingerprint
matches. No searching, no fixed waits; a frame that proves one step also clears the next step's button.
Every step is timed silently (steps.py).
"""
import time
import event_collector as ec
import menus, readers, steps

RETRY = 0.7            # s without any sign of the new screen before the tap is repeated
TRIES = 3
FIRST_TAB = {"drones": "drones_", "pets": "pets_", "construct": "construct_", "stargazing": "stargazing_",
             "archaeology": "archaeology_"}       # menus that open on the tab they were last left on


class Stop(Exception):
    """You started using the game: leave everything as it is."""


class Nav:
    def __init__(self, ptr, top, L, stop=lambda: False, procedure=""):
        self.ptr, self.top, self.L, self.stop, self.procedure = ptr, top, L, stop, procedure

    def see(self, prints):
        """Scores of several fingerprints on one and the same new frame. -> list (0 when unseen)."""
        prints = [p.at(self.L) for p in prints]
        got = ec.look(self.top, lambda im: [p.score(im, self.L) for p in prints], [p.box for p in prints])
        return got or [0.0] * len(prints)

    def names(self, screen):
        pre = FIRST_TAB.get(screen)
        return [n for n in menus.SCREENS if n.startswith(pre)] if pre else [screen]

    def where(self):
        """The screen beside or over the mine right now ('home' = the plain mining screen), or None."""
        ns = [n for n in menus.SCREENS if n != "mine"]
        sc = self.see([menus.SCREENS[n] for n in ns] + [menus.SCREENS["mine"]])
        over = [n for n in ns if n.startswith(("floors", "resources"))]
        best = max(range(len(ns)), key=lambda i: (sc[i] >= menus.SURE and ns[i] in over, sc[i]))
        if sc[best] < menus.SURE or (ns[best] == "home" and sc[-1] < menus.SURE):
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
                if self.see([fp])[0] >= menus.SURE:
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
                hit = [n for n, v in zip(expect, sc) if v >= menus.SURE and (n != "home" or sc[-1] >= menus.SURE)]
                if hit:
                    now = time.perf_counter()
                    steps.record(self.procedure, step or button, True, tries, 1e3 * (first - t0), 1e3 * (now - tap), looks, hit[0])
                    return hit[0]
        steps.record(self.procedure, step or button, False, tries, 1e3 * ((first or time.perf_counter()) - t0), 0, looks,
                     "button not there" if first is None else "no result")
        return None

    def home(self):
        """Close whatever is open. -> True on the plain mining screen."""
        for _ in range(3):
            w = self.where()
            if w == "home":
                return True
            x = "floors_x" if w and w.startswith("floors") else "resources_x" if w and w.startswith("resources") else "menu_x"
            if self.tap(x, "home", "close " + (w or "?").split("_")[0]):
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
    def read(self, fn, boxes, tries=4):
        """fn(img, L) on the live screen, looking only at `boxes` (reference px), until two looks in a row
        agree on something other than None. -> that answer, or None (unreadable: never a guess)."""
        px = [self.L.box(b) for b in boxes]
        last = None
        for _ in range(tries):
            v = ec.look(self.top, lambda im: fn(im, self.L), px)
            if v is not None and v == last:
                return v
            last = v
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

    FLOOR_LIST = (*readers.S(224, 104), *readers.S(660, 726))

    def floor(self, go=None):
        """The floor the mine is on, from the floor list; with `go`, travel there first if it isn't.
        The floor's button is only tapped while it's red (another floor). -> the floor, or None."""
        at = self.go_to("floors")
        if not at:
            return None
        world = 1 if at == "floors_w1" else 2
        page = readers.world_of(go) if go else world
        for turn in range(2):
            if world != page:
                at = self.tap(f"world{page}", "floors_w1" if page == 1 else "floors", "floor list page")
                if not at:
                    return None
                world = page
            if go is None:
                now = self.read(lambda im, L: readers.current_floor(im, L, world), [self.FLOOR_LIST], tries=2)
                if now or turn:
                    return now
                page = 3 - world                              # not on this page: look at the other one
                continue
            break
        t0 = time.perf_counter()
        st = self.read(lambda im, L: readers.floor_state(im, L, go), [self.FLOOR_LIST])
        if st != "other":
            return go if st == "here" else None
        x, y = self.L.pt(*readers.floor_spot(go))
        looks = 0
        for tries in range(1, TRIES + 1):
            if self.stop():
                raise Stop
            tap = time.perf_counter()
            self.ptr.tap(x, y)
            while time.perf_counter() - tap < RETRY:
                looks += 1
                here, sc = ec.look(self.top, lambda im: (readers.floor_state(im, self.L, go),
                                   [menus.SCREENS[k].score(im, self.L) for k in ("home", "mine")]),
                                   [self.L.box(self.FLOOR_LIST), menus.SCREENS["home"].at(self.L).box,
                                    menus.SCREENS["mine"].at(self.L).box]) or (None, [0, 0])
                if here == "here" or min(sc) >= menus.SURE:        # its button turned green, or the list closed itself
                    now = time.perf_counter()
                    steps.record(self.procedure, "travel", True, tries, 1e3 * (tap - t0), 1e3 * (now - tap), looks,
                                 "green" if here == "here" else "list closed")
                    return go
        steps.record(self.procedure, "travel", False, tries, 0, 0, looks, f"floor {go}")
        return None
