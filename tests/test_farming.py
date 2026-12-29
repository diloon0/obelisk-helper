"""The farming task list against a pretend game. Touches neither the real game nor data/.
python tests/test_farming.py"""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], "--no-lock"]
sys.path.insert(0, HERE)
import contracts, farming, readers, tracker      # noqa: E402

TMP = tempfile.mkdtemp()


class TookOver(Exception):
    pass


class Pretend:
    """Behaves like the game as far as the list can tell, and objects to anything forbidden."""

    def __init__(self):
        self.t = 1_000_000 * 1800.0
        self.fl, self.auto, self.cherry, self.ticked = 46, "veinmorpher", True, False
        self.v = {"level": 174.0, "gold": 1e9, "Lapis": 1e6, "Gemini": 100.0, "Beach Veins": 1000.0, "Tin": 5e6}
        self.rate = {"level": 0, "gold": 1e6, "Lapis": 1000.0, "Gemini": .01, "Beach Veins": 1.0, "Tin": 0}
        self.needs_floor = {"Lapis": 43, "Beach Veins": 50, "Gemini": 60}
        self.stars, self.last = {"Gemini": 60}, 62        # the deepest unlocked floor
        self.floor_auto, self.dug, self.deep = False, 0.0, 0.0           # its Auto button; s farmed on the deepest floor, on one above it
        self.c = {"number": 635, "points": 336, "have": 0.0, "need": 60000.0, "floor": 30}
        self.blind, self.broken, self.takeover, self.menu = set(), set(), 0, False
        self.drones, self.paused = "off", {"drones": False, "chain bombs": False}
        self.travels = self.bomb_sets = self.ticks = self.uses = 0
        self.rainbows, self.bombed_t = True, 0.0

    def pass_time(self, s):
        self.t += s
        if self.floor_auto and self.fl < self.last:
            self.deep += s
            if self.deep >= 5:
                self.fl, self.deep = self.fl + 1, 0.0
        elif self.fl == self.last < 62:
            self.dug += s
            if self.dug >= 300:
                self.last, self.dug = self.last + 1, 0.0
                self.fl += self.floor_auto
        for k, r in self.rate.items():
            if self.needs_floor.get(k, self.fl) == self.fl:
                self.v[k] += r * s
        if self.fl == self.c["floor"]:
            self.c["have"] += 100.0 * s

    def complete(self):
        """Auto Complete only takes the bars when the Contracts menu opens (Dec 24)."""
        while self.ticked and self.c["have"] >= self.c["need"]:
            self.c.update(number=self.c["number"] + 1, points=self.c["points"] + 13, have=0.0,
                          floor=31 if self.c["floor"] == 30 else 30)

    def use(self, what):
        self.uses += 1
        self.menu = what
        if self.takeover and self.uses >= self.takeover:
            raise TookOver
        return what not in self.broken

    def home(self):
        if self.menu == "contracts":
            self.shut = self.t
        self.menu = False
        return True

    def top_bar(self, k):
        return None if not self.use("bar") or k in self.blind else float(self.v[k])

    def resource(self, tab, name, kind="ore"):
        want = "bag" if name in readers.VEINS else "star" if name in readers.STARS else "w1" if name in readers.ORES[1] else "w2"
        assert tab == want, (tab, name)
        return None if not self.use("resources") or name in self.blind else float(int(self.v[name]))

    def contract(self):
        opening = self.menu != "contracts"
        if not self.use("contracts") or "contracts" in self.blind:
            return None
        if opening and self.t - getattr(self, "shut", 0) >= .4:       # closed for a moment only: nothing happens
            self.complete()
        self.opened = getattr(self, "opened", 0) + 1
        return {"need": self.c["need"], "full": self.c["have"] >= self.c["need"]} | {k: None if "contract " + k in self.blind else v for k, v in
                (("number", self.c["number"]), ("auto", self.ticked), ("points", self.c["points"]), ("floor", self.c["floor"]))}

    def follow(self, number, floor):
        assert self.menu == "contracts" and (number, floor) == (self.c["number"], self.c["floor"]), "not what the menu shows"
        if not self.use("arrow"):
            return False
        self.arrows = getattr(self, "arrows", 0) + 1
        self.travels += self.fl != floor
        self.fl = floor
        return True

    def set_auto_complete(self, want):
        if not self.use("tick"):
            return False
        self.ticks += self.ticked != want
        self.ticked = want
        return True

    def floor(self, go=None):
        if not self.use("floors"):
            return None
        if go and go > self.last:
            return 0
        if go and go != self.fl:
            self.fl, self.floor_auto = go, False
            self.travels += 1
        return self.fl

    def deepest(self):
        return None if not self.use("floors") else self.last

    def stars_now(self):
        return None if not self.use("floors") else dict(self.stars)

    def star_floor(self, name):
        return None if not self.use("floors") else self.stars.get(name, 0)

    def set_paused(self, what, want):
        if not self.use("pauses"):
            return False
        self.paused[what] = want
        return True

    def set_floor_auto(self, want):
        if not self.use("floor auto"):
            return False
        self.floor_auto = want
        return True

    def set_drones(self, mode):
        assert mode == "off" or not self.paused["drones"], "the paused label covers this button's"
        if not self.use("drones"):
            return False
        self.drones = mode
        return True

    def set_autobomb(self, bomb):
        if not self.use("bombs"):
            return False
        self.bomb_sets += self.auto != bomb
        self.auto = bomb
        return True


def T(kind, goal, item=None, floor=None, bombing="none", bomb=None, count="total"):
    t = dict(kind=kind, goal=goal, item=item, floor=floor, bombing=bombing, bomb=bomb, count=count)
    assert farming.problem(t) is None, farming.problem(t)
    return t


N = [0]


def farm(tasks, repeat=False):
    N[0] += 1
    said, told = [], []
    f = farming.Farm(said.append, told.append, os.path.join(TMP, f"{N[0]}.json"))
    f.said, f.told, f.repeat = said, told, repeat
    f.set_tasks(tasks)
    f.switch(True)
    return f


def run(f, g, secs, until=lambda: False, tick=5.0):
    end = g.t + secs
    while g.t < end and not until():
        f.step(g.t, g)
        assert g.menu is False, "left a menu open"
        if g.rainbows and f.contracting() and f.bombing() == "rainbow" and g.t - g.bombed_t >= 30:
            g.bombed_t = g.t; f.bombed(g.t)                           # a rainbow floor every 30 s
        if g.auto:
            assert g.cherry
        if f.on and f.ready:
            assert set(g.paused.values()) == {f.doing().get("item") == "Valley Veins"}, "drones / chain bombs"
            assert g.drones == ("g_rainbow" if f.bombing() == "rainbow" else "off"), "drones pause on the wrong thing"
        if f.contracting() is False and not f.owe_untick:
            assert not g.ticked, "Auto Complete left ticked"
        if f.on and f.bombing() == "rainbow" and (f.ready or f.armed):
            assert g.auto is None and g.drones == "g_rainbow", "autobomb together with rainbow bombing"
        g.pass_time(tick)


def past(f):
    """The current task is over, unfinished, and the next one starts (what "stuck" does; a skipped one comes again)."""
    f.leave("skipped")


tests = []


def test(fn):
    tests.append(fn)


@test
def one_after_the_other():
    g = Pretend()
    f = farm([T("ore", 2_000_000, "Lapis", 43, "auto", "plenty"), T("vein", 500, "Beach Veins", 50, count="more"), T("gold", 3e9)])
    run(f, g, 100, lambda: f.ready)
    assert (g.fl, g.auto) == (43, "plenty")
    run(f, g, 5000, lambda: f.at == 1)
    assert f.at == 1 and g.v["Lapis"] >= 2e6 and f.marks[0] == "done"
    began = g.v["Beach Veins"]
    run(f, g, 5000, lambda: f.at == 2)
    assert g.fl == 50 and g.auto is None and g.v["Beach Veins"] >= began + 490
    run(f, g, 9000, lambda: f.finished)
    assert f.finished and len(f.told) == 1 and g.v["gold"] >= 3e9


@test
def never_done_while_unreadable():
    g = Pretend(); g.blind.add("Lapis"); g.v["Lapis"] = 9e9
    f = farm([T("ore", 2_000_000, "Lapis", 43), T("gold", 5e12)])
    run(f, g, 60)
    assert f.at == 0 and f.marks[0] == ""
    run(f, g, 600, lambda: f.at == 1)
    assert f.marks[0] == "stuck" and "stuck" in f.told[0]


@test
def window_wont_open_then_does():
    g = Pretend(); g.broken.add("floors")
    f = farm([T("ore", 2_000_000, "Lapis", 43), T("gold", 5e12)])
    run(f, g, 50); g.broken.clear(); run(f, g, 60)
    assert f.at == 0 and f.ready and g.fl == 43 and not f.told


@test
def already_reached_goals_are_passed_over_and_dont_loop():
    g = Pretend(); g.v["Lapis"] = 9e6
    f = farm([T("ore", 2_000_000, "Lapis", 43), T("gold", 5e8)], repeat=True)
    run(f, g, 600)
    assert f.finished and len(f.told) == 1 and f.marks == ["done", "done"]


@test
def repeats_from_the_top():
    g = Pretend()
    f = farm([T("ore", 100_000, "Lapis", 43, count="more"), T("vein", 100, "Beach Veins", 50, count="more")], repeat=True)
    run(f, g, 20000, lambda: sum("again" in s for s in f.said) >= 2)
    assert not f.finished and not f.told and sum("again" in s for s in f.said) == 2


@test
def not_repeating_keeps_the_last_farming_going():
    g = Pretend()
    f = farm([T("ore", 100_000, "Lapis", 43, "auto", "plenty", count="more")])
    run(f, g, 5000, lambda: f.finished)
    g.fl, g.auto = 46, None
    run(f, g, 2000)
    assert (g.fl, g.auto) == (43, "plenty") and len(f.told) == 1


@test
def contracts_tick_follow_and_untick():
    g = Pretend()
    f = farm([T("contracts", 3, count="done", bombing="rainbow"), T("gold", 5e12, floor=40)])
    run(f, g, 60)
    assert g.ticked and g.fl == 30 and g.auto is None
    run(f, g, 9000, lambda: f.at == 1)
    run(f, g, 60)
    assert g.c["number"] >= 638 and not g.ticked and g.fl == 40 and g.travels >= 4


@test
def contract_points():
    g = Pretend()
    f = farm([T("contracts", 360)])
    run(f, g, 9000, lambda: f.finished)
    run(f, g, 60)
    assert g.c["points"] >= 360 and not g.ticked


@test
def contract_points_already_there_never_ticks():
    g = Pretend()
    f = farm([T("contracts", 300)])
    run(f, g, 100)
    assert f.finished and g.ticks == 0


@test
def auto_complete_is_unticked_whatever_ends_the_task():
    for how in ("skip", "off", "stuck", "delete", "restart"):
        g = Pretend()
        a, b = T("contracts", 50, count="done"), T("gold", 5e12)
        f = farm([a, b])
        run(f, g, 60)
        assert g.ticked, how
        if how == "skip":
            f.skip()
        elif how == "off":
            f.switch(False)
        elif how == "stuck":
            g.blind.add("contracts")
        elif how == "delete":
            f.set_tasks([b])
        else:
            path = f.path
            f = farming.Farm(lambda s: None, lambda s: None, path)       # the helper was restarted
            assert f.owe_untick and f.contracting()
            f.skip(); assert f.at == 0 and f.task()["kind"] == "gold"
        for _ in range(400):
            f.step(g.t, g); g.pass_time(5)
        assert not g.ticked and not f.owe_untick, how


@test
def you_take_over_midway_and_it_confirms_everything_after():
    g = Pretend()
    f = farm([T("contracts", 50, count="done", bombing="auto", bomb="exp")])
    g.takeover = 3
    try:
        run(f, g, 60)
        raise AssertionError("no takeover")
    except TookOver:
        assert g.menu                                    # the menu stays as it is: the game is yours
    g.takeover, g.menu = 0, False
    f.back_off(); run(f, g, 60)
    assert g.ticked and f.ready
    g.ticked, g.fl, g.auto = False, 12, "cherry"         # you changed all of it
    f.back_off(); run(f, g, 60)
    assert (g.ticked, g.fl, g.auto) == (True, 30, "exp")


@test
def nothing_is_touched_when_all_is_right():
    g = Pretend()
    f = farm([T("ore", 2e9, "Lapis", 43, "auto", "plenty")])
    run(f, g, 60)
    n = g.travels, g.bomb_sets
    for _ in range(5):
        f.back_off(); run(f, g, 60)
    assert (g.travels, g.bomb_sets) == n


@test
def stars_move():
    g = Pretend()
    f = farm([T("star", 150, "Gemini")])
    run(f, g, 60); assert g.fl == 60
    g.stars["Gemini"] = g.needs_floor["Gemini"] = 41
    run(f, g, 1900); assert g.fl == 41
    del g.stars["Gemini"]; run(f, g, 1800); assert g.fl == 41 and not f.told
    g.stars["Gemini"] = 7; run(f, g, 1900); assert g.fl == 7


@test
def the_floor_list_lags():
    for lag in (0, 4, 7, 20, 50, 140):                      # s past :00 before the list shows the stars' new floors
        g = Pretend(); g.stars["Gemini"] = 41
        f = farm([T("star", 9999, "Gemini")]); f.on = True
        run(f, g, 1800 - g.t % 1800 + lag, tick=1.0); assert g.fl == 41
        g.stars["Gemini"] = 7
        late = g.t; run(f, g, 200, lambda: g.fl == 7, tick=1.0); assert g.fl == 7 and g.t - late <= 95, (lag, g.t - late)
    n = g.uses; run(f, g, 1500, tick=1.0); assert g.uses - n < 80            # and not all the time


def star_list(aries=360):
    g = Pretend()
    g.stars = {"Aries": 8, "Virgo": 23}
    g.v.update(Scorpio=487.0, Aries=337.0, Virgo=17.0)
    g.rate.update(Scorpio=.02, Aries=.02, Virgo=.02)
    g.needs_floor.update(Scorpio=21, Aries=8, Virgo=23)
    f = farm([T("star", 700, "Scorpio"), T("vein", 9e9, "Beach Veins"), T("star", aries, "Aries"), T("star", 20000, "Virgo", count="more")])
    f.done = []
    f.on_done = lambda *a: f.done.append(a)
    return f, g


@test
def another_star_meanwhile():
    f, g = star_list()                                      # Scorpio is on a locked floor: Aries, not the vein in between
    run(f, g, 120)
    s = f.summary()
    assert (g.fl, f.at, f.sub, f.marks) == (8, 0, 2, [""] * 4) and "Scorpio is probably on a locked floor" in f.said[-2]
    assert s["tasks"][0]["now"] and s["tasks"][0]["value"] == "487" and s["tasks"][0]["part"] == round(487 / 700, 4) and s["tasks"][2]["meanwhile"] and s["tasks"][2]["value"] == "338", s
    assert "Meanwhile Aries: 338 now, 22 to go" in s["status"] and f.starts == [None, None, 337, None], (s["status"], f.starts)
    n = len(f.said); f.back_off(); run(f, g, 60); assert g.fl == 8 and len(f.said) == n
    g.stars["Scorpio"] = 21                                 # the stars move: back to Scorpio
    run(f, g, 1900, lambda: f.sub is None and f.value); assert (g.fl, f.at, f.sub, f.starts[0]) == (21, 0, None, 487) and not f.done
    del g.stars["Scorpio"]                                  # locked again: Aries reaches its goal, then it's Virgo's turn
    run(f, g, 6000, lambda: f.done)
    assert f.done == [("Aries stars: reach 360", "Next: Scorpio stars: reach 700")] and f.marks == ["done", "", "", ""] and f.at == 1
    assert [t["item"] for t in f.tasks] == ["Aries", "Scorpio", "Beach Veins", "Virgo"] and f.starts == [None, 487, None, None]
    run(f, g, 300); assert (g.fl, f.at, f.sub, f.starts[3]) == (23, 1, 3, 17)
    f2 = farming.Farm(f.said.append, f.told.append, f.path)       # restarted meanwhile: Virgo's count goes on
    assert f2.starts == [None, 487, None, 17] and f2.sub is None
    run(f2, g, 300); assert f2.sub == 3 and f2.starts[3] == 17 and f2.doing()["item"] == "Virgo"
    past(f2); assert f2.at == 2 and f2.marks[1] == "skipped" and f2.sub is None and f2.starts == [None, 487, None, 17]
    past(f2); run(f2, g, 60); assert f2.at == 3 and f2.start == 17 and f2.value > 20      # what was farmed meanwhile counts
    assert not f.told


@test
def no_star_can_be_reached():
    f, g = star_list(5000); g.stars = {}; del f.tasks[1], f.marks[1], f.starts[1]
    g.fl = 40
    run(f, g, 600); assert g.fl == 40 and f.sub is None and f.at == 0 and sum("waiting until the stars move" in s for s in f.said) == 1
    assert f.value is None and "Waiting" in f.status() and "the helper waits until the stars move" in f.summary()["why"], f.status()
    f, g = star_list(5000); g.stars = {}; g.fl = 40             # with a vein in the list: that, then
    run(f, g, 600); assert (f.sub, g.fl, f.at) == (1, 54, 0) and "farming Beach Veins until the stars move" in "".join(f.said), f.said
    g.stars = {"Virgo": 23}; run(f, g, 1900); assert (f.sub, g.fl) == (3, 23)
    g.stars = {"Virgo": 23, "Aries": 8}; run(f, g, 1900); assert (f.sub, g.fl) == (2, 8)     # the first in the list that can


@test
def the_last_star_cant_be_reached():
    g = Pretend(); g.v.update(Virgo=5.0, Aries=5.0, Leo=5.0); g.rate.update(Virgo=0, Aries=0, Leo=0)       # Dec 26, 1 AM: stood
    f = farm([T("star", 1, "Virgo"), T("star", 1, "Aries"), T("star", 20000, "Gemini", count="more")])      # still for 30 min
    run(f, g, 200, lambda: f.at == 2 and f.value); assert g.fl == 60 and f.starts[2] == 100, (f.at, g.fl, f.starts)
    g.stars = {"Virgo": 9, "Aries": 12, "Leo": 3}; run(f, g, 1900)
    s = f.summary(); assert (g.fl, f.at, f.sub, f.star, f.starts[2]) == (12, 2, None, "Aries", 100) and "Meanwhile Aries stars" in f.status()
    assert s["why"] == "Gemini is probably on a locked floor right now, so the helper farms Aries stars until the stars move."
    assert not s["eta"] and s["tasks"][2]["now"] and not any(t.get("meanwhile") for t in s["tasks"])
    n = len(f.said); f.back_off(); run(f, g, 1000); assert len(f.said) == n
    g.stars = {"Leo": 3}; run(f, g, 1900); assert (g.fl, f.star) == (3, "Leo")                             # not in the list: better than nothing
    g.stars = {"Gemini": 29, "Aries": 12}; g.needs_floor["Gemini"] = 29
    run(f, g, 1900); assert (g.fl, f.star, f.out, f.starts[2]) == (29, None, "", 100) and f.value and not f.summary()["why"]
    g.stars = {"Aries": 12}; run(f, g, 1900); assert f.star == "Aries"
    f.set_tasks(f.tasks + [T("gold", 9e12)]); run(f, g, 60); assert f.sub == 3 and f.star is None and f.at == 2      # a task you add goes first
    f.set_tasks(f.tasks[:3]); run(f, g, 60); assert (f.star, f.sub, f.at) == ("Aries", None, 2)
    g.broken.add("bombs"); f.back_off(); run(f, g, 200); assert f.at == 2 and f.marks[2] == "" and not f.finished and not f.told
    g.broken.clear(); run(f, g, 1900); assert f.star == "Aries"
    past(f); run(f, g, 60); assert f.finished and f.out and f.star == "Aries"                             # the end of the list keeps on, too


@test
def locked_floors_wait():
    def new(*more):
        g = Pretend(); g.last = 53; g.stars = {"Aries": 8}; g.v.update({"Valley Veins": 92173.0, "Aries": 5.0, "Tin": 5e6, "Cocore": 1.0}); g.rate["Cocore"] = 0; g.rate["Valley Veins"] = 10.0
        g.needs_floor["Valley Veins"] = 56; g.rate["Aries"] = 0
        return g, farm([T("vein", 118400, "Valley Veins", bombing="auto", bomb="veinmorpher"), T("contracts", 700, count="number"), *more])
    g, f = new(T("ore", 9e9, "Cocore"), T("ore", 9e9, "Tin", 18, "auto", "plenty"))       # Dylan, Dec 25: 56 was locked
    run(f, g, 60); s = f.summary()
    assert (f.at, f.sub, g.fl, g.auto, g.ticked) == (0, 3, 18, "plenty", False) and not any(g.paused.values()), (f.sub, g.fl, g.auto)
    assert s["why"] == "Floor 56 is locked right now, so the helper farms Tin until it opens." and s["tasks"][3]["meanwhile"] and s["tasks"][3]["value"]
    assert "Floor 56 is locked. Meanwhile Tin: 5m now" in f.status() and sum("locked" in x for x in f.said) == 1 and not f.told, (f.status(), f.said)
    n = g.travels; run(f, g, 4000); assert (f.at, f.sub, g.travels, len(f.marks)) == (0, 3, n, 4) and sum("locked" in x for x in f.said) == 1
    g.last = 57; f.back_off()                                                              # you opened it: noticed as soon as you leave
    run(f, g, 30, lambda: f.ready); assert (g.fl, f.sub, g.auto, f.out) == (56, None, "veinmorpher", "") and all(g.paused.values())
    run(f, g, 5000, lambda: f.at == 1); assert f.marks[0] == "done"
    g, f = new(T("ore", 9e9, "Tin", 18)); run(f, g, 60); g.last = 60; run(f, g, 1000); assert g.fl == 56     # or within 15 minutes
    g, f = new(); run(f, g, 60); assert (f.star, g.fl, f.at) == ("Aries", 8, 0)              # only Contracts below it: any star
    g.stars = {"Aries": 26}; run(f, g, 1900); assert g.fl == 26
    past(f); assert (f.at, f.out, f.star, f.shut) == (1, "", None, None)
    g, f = new(); g.stars = {}; run(f, g, 60); assert "Waiting" in f.status() and f.at == 0 and f.marks[0] == ""
    g = Pretend(); g.last = 53; f = farm([T("vein", 9e9, "Beach Veins")]); run(f, g, 60)    # floors 49 to 54: the deepest open one
    assert g.fl == 53 and not f.out and f.ready
    g = Pretend(); g.last = 48; f = farm([T("vein", 9e9, "Beach Veins"), T("gold", 9e12)]); run(f, g, 60)
    assert f.sub == 1 and f.value and "Every floor with Beach Veins is locked" in f.status() and "Meanwhile Gold" in f.status(), f.status()
    g.broken.add("floors"); f.back_off(); run(f, g, 90); assert f.at == 0 and not f.told, f.told
    g.broken.clear(); run(f, g, 1900); assert f.sub == 1 and f.at == 0


@test
def climbing():
    def new(goal=56, *more, bombing="auto"):
        g = Pretend(); g.last = 53; g.fl = 18; g.v.update({"Valley Veins": 9e4, "Tin": 5e6}); g.needs_floor["Valley Veins"] = 56
        f = farm([T("climb", goal, bombing=bombing, bomb="veinmorpher" if bombing == "auto" else None), *more]); f.done = []
        f.on_done = lambda *a: f.done.append(a)
        return g, f
    # Auto takes the mine down from floor 18; the helper only looks, and never travels (that switches Auto off)
    g, f = new(56, T("ore", 9e9, "Tin", 18))
    run(f, g, 60); assert g.fl > 20 and (g.floor_auto, g.auto, f.climbing, f.starts[0], g.travels) == (True, "veinmorpher", True, 18, 0), (g.fl, f.starts)
    assert farming.title(f.tasks[0]) == "Climb to floor 56, autobomb Veinmorpher"
    run(f, g, 400); assert g.fl >= 53 and any("on floor 53" in x for x in f.said) and 0.9 < f.summary()["tasks"][0]["part"] < 1 and "left, done around" in f.estimate(g.t)
    f2 = farming.Farm(f.said.append, f.told.append, f.path); assert f2.climbing and f2.start == 18             # restarted meanwhile
    run(f, g, 1500, lambda: f.at == 1); assert g.last == 56 and g.travels == 0 and f.done == [("Climb to floor 56, autobomb Veinmorpher", "Next: Tin ores: reach 9b, floor 18")]
    run(f, g, 30); assert g.fl == 18 and not g.floor_auto and not f.climbing and f.ready                          # off before it leaves
    g, f = new(18, T("gold", 9e12)); run(f, g, 30); assert f.marks[0] == "done" and not g.floor_auto and g.fl == 18    # there already
    g, f = new(30, T("gold", 9e12)); run(f, g, 200, lambda: f.at == 1); assert f.marks[0] == "done" and g.fl >= 30 and g.last == 53  # an unlocked floor: it goes there
    g, f = new(54); run(f, g, 900); assert f.finished and g.fl == 54 and not g.floor_auto and not f.climbing      # the last task: it stays there
    run(f, g, 4000); assert g.fl == 54 and not g.floor_auto and g.last > 54
    g, f = new(56, T("gold", 9e12)); run(f, g, 60); f.skip(); run(f, g, 60)                                        # skipped: Auto goes off, too
    at = g.fl; run(f, g, 120); assert g.fl == at and not g.floor_auto and f.ready and g.auto is None
    g, f = new(bombing="rainbow"); run(f, g, 60); assert g.drones == "g_rainbow" and g.auto is None and g.floor_auto
    g, f = new(); run(f, g, 60); g.fl, g.floor_auto = 20, False; run(f, g, 40); assert g.floor_auto and g.fl > 20 and g.travels == 0  # you switched it off
    g, f = new(); g.broken.add("floor auto"); run(f, g, 60); assert f.at == 0 and "Auto button on" in f.status(), f.status()
    g, f = new(); g.broken.add("floors"); run(f, g, 30); assert "floor list" in f.status(), f.status()
    g, f = new(60); g.fl = 53; g.dug = -9e9; run(f, g, 11 * 3600, tick=20.0); assert f.at == 0 and not f.finished
    run(f, g, 2 * 3600, tick=20.0); assert f.marks[0] == "stuck" and f.told
    # a locked floor, with a climb below it: it climbs meanwhile, and goes back by itself
    g = Pretend(); g.last = g.fl = 53; g.v["Valley Veins"] = 9e4; g.needs_floor["Valley Veins"] = 56; g.rate["Valley Veins"] = 1.0
    f = farm([T("vein", 2e5, "Valley Veins"), T("climb", 58)]); run(f, g, 60)
    assert f.sub == 1 and g.floor_auto and "Meanwhile the climb to floor 58: 53 now, 5 to go" in f.status(), f.status()
    run(f, g, 1100); assert (f.at, f.sub, g.fl, g.floor_auto, f.climbing, f.ready) == (0, None, 56, False, False, True), (f.sub, g.fl, g.last)
    g = Pretend(); g.stars = {"Aries": 62}; g.v["Aries"] = 1.0; g.rate["Aries"] = 0; g.floor_auto = True              # you left it on: it would wander off
    f = farm([T("star", 9999, "Aries")]); run(f, g, 60); assert g.fl == 62 and not g.floor_auto
    for goal, bad in ((0, 1), (1, 0), (62, 0), (63, 1), (5.5, 1)):
        assert bool(farming.problem(dict(kind="climb", goal=goal, bombing="none"))) == bool(bad), goal


@test
def a_stand_in_in_trouble():
    f, g = star_list(5000); g.blind = {"Aries"}                 # Aries can't be read: never Scorpio's fault
    run(f, g, 900); assert f.at == 0 and f.sub is None and f.marks == [""] * 4 and any("couldn't farm" in s for s in f.said) and not f.told
    g.blind = set(); run(f, g, 1900); assert f.sub == 2 and g.fl == 8
    g.rate["Aries"] = 0; run(f, g, 8 * 3600); assert f.at == 0 and f.sub == 2 and not f.told    # nothing comes: still no reason to move on


@test
def editing_with_a_stand_in():
    f, g = star_list(); run(f, g, 120); a, b, c, d = f.tasks
    f.set_tasks([a, d, c, b]); run(f, g, 60); assert (f.at, f.sub, g.fl) == (0, 1, 23) and f.starts[2] == 337      # Virgo comes first now
    f.set_tasks([a, c, b]); assert f.sub is None; run(f, g, 60); assert (f.sub, g.fl) == (1, 8)
    f.set_tasks([c, a, b]); run(f, g, 60); assert (f.at, f.sub) == (1, 2)      # it's above now: the vein is all that's left to stand in
    f.switch(False); assert f.bombing() is None and f.status() == "Off" and not any(t.get("meanwhile") for t in f.summary()["tasks"])
    f.rewind(); assert f.starts == [None] * 3
    f, g = star_list(); run(f, g, 120); f.set_tasks([f.tasks[2]]); assert f.sub is None and f.at == 0 and f.task()["item"] == "Aries"


@test
def old_saved_list():
    f = farm([T("vein", 9e9, "Beach Veins"), T("star", 5, "Aries", count="more")]); f.at = 1; f.save()
    d = json.load(open(f.path)); del d["starts"]; d["start"] = 330; json.dump(d, open(f.path, "w"))
    assert farming.Farm(print, print, f.path).starts == [None, 330]


@test
def no_progress_moves_on():
    g = Pretend()
    f = farm([T("ore", 1e9, "Tin", 1), T("level", 175)])
    run(f, g, 4 * 3600, lambda: f.at == 1, tick=30)
    assert f.marks[0] == "stuck"
    run(f, g, 24 * 3600, tick=60)                        # levels can take days: never stuck
    assert f.at == 1 and not f.finished


@test
def checks_arent_too_often():
    g = Pretend()
    f = farm([T("ore", 100e6, "Lapis", 43)])
    run(f, g, 3600); n = g.uses
    assert n < 90, n                                     # once a minute, plus the setup checks


@test
def restart_carries_on():
    g = Pretend()
    f = farm([T("vein", 10, "Beach Veins", 50, count="more"), T("ore", 500_000, "Lapis", 43, count="more")])
    run(f, g, 2000, lambda: f.at == 1 and f.start is not None)
    start = f.start; run(f, g, 200)
    f2 = farming.Farm(lambda s: None, lambda s: None, f.path)
    assert (f2.on, f2.at, f2.start, f2.marks) == (True, 1, start, ["done", ""])


@test
def changing_the_list_while_farming():
    g = Pretend()
    a, b, c = T("ore", 9e9, "Lapis", 43), T("vein", 9e9, "Beach Veins", 50), T("gold", 5e12, floor=40)
    f = farm([a, b]); run(f, g, 60)
    f.order("set_tasks", [b, a]); f.do_orders(); run(f, g, 60)
    assert f.at == 1 and g.fl == 43                      # moved down: still the one being farmed
    f.order("set_tasks", [b, c]); f.do_orders(); run(f, g, 60)
    assert f.at == 1 and g.fl == 40                      # replaced: the new one starts
    f.order("skip"); f.do_orders(); assert not f.finished and f.at == 1       # nothing to go on to: it carries on
    past(f); assert f.finished
    f.order("set_tasks", [b, c, a]); f.do_orders(); run(f, g, 60)
    assert not f.finished and f.at == 2 and g.fl == 43   # added after the end: farmed
    f.order("set_tasks", []); f.do_orders(); run(f, g, 60)
    assert not f.on and f.status() == "Off"


@test
def finds_the_floor_by_itself():
    g = Pretend()                                        # Dylan's list, Dec 23: "Beach Veins" with no floor stayed on 8
    g.fl = 8
    f = farm([T("vein", 9e9, "Beach Veins", None, "auto", "veinmorpher")])
    run(f, g, 60); assert g.fl == 54 and f.ready
    g.fl = 50; f.back_off(); run(f, g, 60); assert g.fl == 50        # also a beach floor: fine as it is
    for item, want in (("Singularity", 30), ("Runite", 10), ("Tin", 2), ("Cocore", 62), ("Quartz", 46)):
        g.fl = 60; f = farm([T("ore", 9e9, item)]); g.v[item] = 1; g.rate[item] = 0
        run(f, g, 30); assert g.fl == want, (item, g.fl)
    g.fl = 12; f = farm([T("gold", 9e12)]); run(f, g, 60); assert g.fl == 12
    assert farming.items("vein") == [n + " Veins" for n in ("Stone", "Magma", "Virtual", "Space", "Cloud", "Atomic",
                                                            "Deepsea", "Beach", "Valley")]
    assert all(i in readers.FLOORS for k in ("ore", "bar", "vein") for i in farming.items(k))


@test
def says_what_it_cannot_read():
    g = Pretend(); g.broken.add("contracts")
    f = farm([T("contracts", 640, count="number"), T("gold", 9e12)])
    run(f, g, 5); assert "Couldn't read the Contracts menu" in f.status(), f.status()
    g.broken.clear(); run(f, g, 60); assert f.at == 0 and "to go" in f.status(), f.status()


@test
def bombing_never_waits_for_the_contracts_menu():
    g = Pretend(); g.blind.add("contracts")              # Dec 23: one unreadable number there stopped all bombing
    f = farm([T("contracts", 640, count="number", bombing="rainbow"), T("gold", 9e12)])
    run(f, g, 60); assert f.armed and not f.ready and g.auto is None and g.drones == "g_rainbow"
    g.auto, g.drones = "exp", "off"; f.back_off(); assert not f.armed          # you changed things: not until confirmed
    run(f, g, 25); assert f.armed and g.auto is None and g.drones == "g_rainbow"


@test
def same_contract_number_means_stay():
    g = Pretend(); g.c["need"] = 1e12
    f = farm([T("contracts", 640, count="number")])
    run(f, g, 600); assert g.fl == 30 and g.travels == 1
    g.blind.add("contract floor"); run(f, g, 2000); assert f.at == 0 and f.ready and g.travels == 1 and not f.told
    g.fl = 5; f.back_off(); run(f, g, 60); assert g.fl == 30                    # you moved the mine: back to its floor
    g.blind.clear(); g.c["need"] = 60000.0; run(f, g, 900); assert g.c["number"] > 636 and g.travels > 3


@test
def small_vein_goal_is_noticed_soon():
    g = Pretend(); g.fl = 54; g.rate["Beach Veins"] = 0; g.needs_floor.pop("Beach Veins")      # Dec 23: 5 more took 15 min
    f = farm([T("vein", 5, "Beach Veins", None, "auto", "veinmorpher", "more"), T("gold", 9e12)])
    run(f, g, 600); assert f.at == 0
    g.v["Beach Veins"] += 300; run(f, g, 65); assert f.at == 1


@test
def time_left():
    import time
    f = farm([T("vein", 10_000, "Beach Veins", None), T("gold", 9e12)])
    assert f.estimate() == ""
    t0 = time.mktime((2026, 12, 23, 18, 0, 0, 0, 0, -1))
    task = f.task()

    def count(s, v):
        f.value = v
        f.keep_count(task, v, t0 + s)
        return f.estimate(t0 + s)
    assert "measuring" in count(0, 1000) and "measuring" in count(60, 1300)
    assert count(300, 2500) == "5.0 per second: about 25 min left, done around Wed Dec 23, 6:30 PM", f.estimate(t0 + 300)
    for s in range(330, 1501, 30):                            # it slows down to 1 a second: only the last 10 min count
        said = count(s, 2500 + s - 300)
    assert abs(f.rate - 1) < .01 and len(f.counts) <= 22, (f.rate, len(f.counts))
    assert said == "1.0 per second: about 1 h 45 min left, done around Wed Dec 23, 8:10 PM", said
    assert sum("done around" in x for x in f.said) == 1       # one line in the log, not one per check
    assert "about 1 h 35 min left, done around Wed Dec 23, 8:10 PM" in f.estimate(t0 + 2100)      # it counts down by itself
    assert "any moment" in f.estimate(t0 + 9e4)
    assert "1.0 per second: about 2 h 46 min left at its last pace" in count(1530, 50) and len(f.counts) == 1, f.estimate(t0 + 1530)    # spent some
    for s in range(1560, 2400, 30):
        count(s, 50)
    assert "measuring" in f.estimate(t0 + 2400)               # nothing coming in: no made-up time
    assert "about 2 d 11 h left, done around Sat Dec 26, 5:44 AM" in count(2460, 78), f.estimate(t0 + 2460)
    f.skip(); assert f.estimate() == "" and not f.counts      # the next task starts afresh
    star = T("star", 3, "Aries", count="more"); f.start = 0
    for s in range(0, 3000, 60):                              # stars come one at a time: an hour's worth counts
        f.value = s // 1500; f.keep_count(star, s // 1500, t0 + s)
    assert f.rate and farming.pace(f.rate) == "1.2 per hour", farming.pace(f.rate)
    assert [farming.pace(x) for x in (7090, 3.25, .5, .001)] == ["7,090 per second", "3.2 per second", "30.0 per minute", "3.6 per hour"]
    assert [farming.span(x) for x in (20, 300, 17000, 200000)] == ["under a minute", "5 min", "4 h 43 min", "2 d 7 h"]


@test
def contract_number():
    g = Pretend()
    f = farm([T("contracts", 640, count="number", bombing="rainbow")])
    run(f, g, 60); assert g.drones == "g_rainbow" and g.auto is None
    run(f, g, 9000, lambda: f.finished); run(f, g, 60); assert 640 <= g.c["number"] <= 641 and not g.ticked
    f = farm([T("contracts", 640, count="number")]); n = g.ticks; run(f, g, 60); assert f.finished and g.ticks == n


@test
def contracts_are_looked_at_once_after_every_rainbow_bombing():
    g = Pretend(); g.c["need"] = 1000.0; g.rainbows = False
    f = farm([T("contracts", 700, count="number", bombing="rainbow")])
    f.tally.path = os.path.join(TMP, "bombs.csv")
    f.bombed(g.t); run(f, g, 3, lambda: f.ready, .2)                  # not set up yet: nothing to look at
    g.pass_time = lambda s: setattr(g, "t", g.t + s)                  # only bombs bring bars
    run(f, g, 5, tick=.2); assert g.fl == 30
    n = g.opened; run(f, g, 600, tick=1); assert g.opened == n        # no bombing: no look
    run(f, g, 400, tick=1); assert n < g.opened <= n + 3              # but the regular set-up check, every 15 min

    def bomb(bars, looks=1):
        n = g.opened; f.bombed(g.t)
        assert f.look; g.c["have"] += bars; run(f, g, .1, tick=.1); assert g.opened == n + 1, "at once"
        run(f, g, 1.5, tick=.1); assert g.opened == n + looks and not f.look, "one look, soon"
        run(f, g, 28, tick=.2); assert g.opened == n + looks and not f.why
    n = f.tally.number; a = getattr(g, "arrows", 0)
    bomb(400); assert g.c["number"] == n and getattr(g, "arrows", 0) == a and g.fl == 30           # same number: no arrow
    bomb(400); assert g.fl == 30
    bomb(400); assert g.c["number"] == n + 1 and g.arrows == a + 1 and g.fl == 31 == g.c["floor"]
    bomb(1000); assert g.arrows == a + 2 and g.fl == 30
    k = g.opened; f.bombed(g.t); f.bombed(g.t, True); g.c["have"] += 1000
    run(f, g, 20, tick=.2); assert g.opened == k + 1                  # a second bomb on that floor before the look: still one
    f.bombed(g.t); f.back_off(); run(f, g, 5, tick=.2)                # you go into the game
    g.c["have"] += 1000; f.bombed(g.t); run(f, g, 5, tick=.2)
    rows = [(int(r["contract"]) - n, r["rainbow_floors"], r["follow_up_bombs"], r["counted_from_start"])
            for r in tracker.load(f.tally.path)]
    assert rows == [(0, "3", "0", "no"), (1, "1", "0", "yes"), (2, "1", "1", "yes"), (3, "2", "0", "no")], rows
    g.complete, done = lambda: None, g.complete                       # full, but not taken: one more look, no more
    g.c["have"] += 1000; bomb(0, 2)
    g.complete = done; bomb(0); assert g.fl == g.c["floor"]
    g.broken.add("arrow"); g.c["have"] += 1000; f.bombed(g.t); run(f, g, 8, tick=.2)
    assert g.fl == g.c["floor"] and f.ready                           # the arrow failed: the floor list did it
    past(f); assert f.tally.number is None


@test
def contracts_after_a_prestige():
    g = Pretend(); g.c.update(number=1, need=10.0, have=5000.0, floor=1); g.rainbows = False      # Dec 28: Contract 1, its bar full
    f = farm([T("contracts", 700, count="number", bombing="rainbow")])
    run(f, g, 10, tick=.2)
    assert g.ticked and f.ready and g.c["number"] > 1 and f.contract == (g.c["number"], g.fl), (g.c, f.contract)


@test
def contract_summary():
    said = []
    y = contracts.Tally(said.append, os.path.join(TMP, "tally.csv"))
    y.bombed(); assert y.seen(600, 1000.0, 5, 93.49e6) == 0 and y.floors == 0     # the first look only says where it is
    t, n = 1000.0, 600
    for need in [1] * 12 + [2, 1, 2, 2, 2, 3, 2, 2]:
        for _ in range(need):
            y.bombed(); t += 9; assert y.seen(n, t) == 0
        n += 1; assert y.seen(n, t + 1, 9) == 1
    y.bombed(); assert y.seen(n + 4, t) == 4 and "3 more had their bars" in said[-1]
    y.bombed(); assert y.seen(n + 500, t) == 0 and y.seen(5, t) == 0 and y.floors == 0    # a number read wrongly, or a reset
    rows = tracker.load(y.path); assert len(rows) == 24 and rows[1]["seconds"] == "9", rows[1]
    out = contracts.summary(rows); assert "Usually 2 or more rainbow floors from about contract 610." in out, out
    assert "No contract" in contracts.summary([]) and "Usually" not in contracts.summary(rows[:10])


@test
def valley_veins_are_special():
    g = Pretend(); g.fl, g.v["Valley Veins"], g.rate["Valley Veins"], g.needs_floor["Valley Veins"] = 60, 78000.0, 10.0, 56
    f = farm([T("vein", 80000, "Valley Veins", bombing="auto", bomb="veinmorpher"), T("vein", 2000, "Beach Veins", bombing="auto", bomb="veinmorpher"),
              T("vein", 1e6, "Valley Veins", 58, "rainbow"), T("gold", 9e12, bombing="rainbow")])
    run(f, g, 100, lambda: f.ready)                            # on another Valley floor, yet it goes to 56
    assert (g.fl, g.auto) == (56, "veinmorpher") and all(g.paused.values()) and "on floor 56" in f.said[-1]
    g.fl, g.paused = 57, {"drones": False, "chain bombs": False}; f.back_off()       # you changed things: put right again
    run(f, g, 5, lambda: f.ready); assert g.fl == 56 and all(g.paused.values())
    run(f, g, 5000, lambda: f.at == 1 and f.ready); assert g.fl == 54 and not any(g.paused.values())
    past(f); run(f, g, 60); assert g.fl == 58 and all(g.paused.values()) and g.drones == "g_rainbow"       # your own floor counts
    f.back_off(); run(f, g, 60); assert f.ready
    past(f); run(f, g, 60); assert f.ready and not any(g.paused.values()) and g.drones == "g_rainbow"
    g.broken.add("pauses"); f.back_off(); run(f, g, 60); assert not f.ready and "going" in f.why


@test
def drone_button_wont_change():
    g = Pretend(); g.broken.add("drones")
    f = farm([T("gold", 9e12, bombing="rainbow"), T("gold", 9e12)])
    run(f, g, 80); assert f.at == 0 and not f.ready
    g.broken.clear(); run(f, g, 60); assert f.ready and g.drones == "g_rainbow"


@test
def an_unknown_screen_costs_no_task():
    g = Pretend(); g.broken.update(("floors", "resources", "bombs", "drones", "pauses")); g.unknown = True; g.needs_floor["Beach Veins"] = 54
    f = farm([T("vein", 1500, "Beach Veins", bombing="auto", bomb="veinmorpher"), T("star", 20000, "Gemini", count="more")])
    run(f, g, 5400)
    assert f.at == 0 and f.marks == ["", ""] and not f.finished and len(f.told) == 1, (f.at, f.marks, f.told)
    g.broken.clear(); g.unknown = False
    run(f, g, 90); assert f.ready and f.at == 0
    run(f, g, 1200); assert f.at == 1 and f.marks[0] == "done"
    g.broken.update(("floors", "resources", "bombs", "drones", "pauses")); g.unknown = True; f.back_off()
    run(f, g, 600); assert f.at == 1 and len(f.told) == 2 and f.start is not None, f.told     # told again about a new one


@test
def a_menu_that_wont_close_costs_no_task():
    """Dec 28: the floor list's X did nothing for 7 minutes, and Cancer, the last task, was given up."""
    g = Pretend(); g.broken.update(("floors", "resources", "bombs", "drones", "pauses")); g.wont_close = True
    f = farm([T("star", 20000, "Gemini")])
    run(f, g, 420)
    assert f.at == 0 and f.marks == [""] and not f.finished and len(f.told) == 1 and "won't close" in f.told[0], (f.marks, f.told)
    g.broken.clear(); g.wont_close = False
    run(f, g, 61); assert f.ready and not f.fails


@test
def a_finished_list_never_misses_the_stars_moving():
    g = Pretend(); g.rate["Gemini"] = 1.0
    f = farm([T("star", 150, "Gemini")])
    run(f, g, 200); assert f.finished
    g.broken.update(("floors", "drones", "pauses")); f.ready, f.next = False, 0.0
    run(f, g, 200)
    assert f.finished and f.next <= farming.Farm.rotation(g.t), (f.next - g.t)


@test
def numbers_and_words():
    P = farming.parse
    assert [P(x) for x in ("200m", "1.5B", "1,500", "2 t", "", "abc", "-5", "0", "nan", "m")] == [200_000_000, 1_500_000_000, 1500, 2 * 10**12] + [None] * 6
    assert farming.short(200e6) == "200m" and farming.short(1500) == "1,500"
    assert farming.problem(dict(kind="ore", goal=5, item="Nope")) and farming.problem(dict(kind="gold", goal=0))
    assert farming.problem(dict(kind="gold", goal=5, floor=63)) and farming.problem(dict(kind="gold", goal=5, bombing="auto"))


def visit(f, g, secs=20.0, spend=(), gain=False):
    """You're in the game for a while, and maybe buy something."""
    for _ in range(int(secs / 5)):
        f.back_off(); f.waiting = True
        f.used = g.t
        if gain:
            g.pass_time(5.0)
        else:
            g.t += 5.0
    for name, n in dict(spend).items():
        if name == "points":
            g.c["points"] -= n
        else:
            g.v[name] -= n
    f.used, f.waiting = g.t, False
    g.t += .2


def lines(f):
    return [m for m in f.said if "you spent" in m]


@test
def spending_lowers_the_goal():
    g = Pretend(); g.v["Gemini"] = 675.0; g.rate["Gemini"] = 0
    f = farm([T("star", 2636, "Gemini"), T("star", 9000, "Gemini"), T("gold", 5e12)])
    run(f, g, 300)
    assert f.value == 675 and not lines(f)
    left = f.left(f.task(), f.value); same = f.task(); part = f.summary()["tasks"][0]["part"]
    visit(f, g, spend={"Gemini": 528})
    run(f, g, 15, tick=1.0)
    assert f.value == 147 and f.task() is same and same["goal"] == 2108 and f.left(same, f.value) == left, (f.value, same)
    assert f.tasks[1]["goal"] == 9000 - 528 and f.starts[0] == 675 - 528 and part == round(675 / 2636, 4) and f.summary()["tasks"][0]["part"] == round(147 / 2108, 4)
    assert len(lines(f)) == 2 and "spent about 528 Gemini stars" in lines(f)[0] and "reach 2,108" in lines(f)[0], lines(f)
    again = farming.Farm(print, print, f.path)                       # it's saved
    assert again.tasks[0]["goal"] == 2108 and again.have["star/Gemini"][0] == 147
    visit(f, g); run(f, g, 2000)                                     # once only
    assert same["goal"] == 2108
    visit(f, g, spend={"Gemini": 100}); run(f, g, 3, tick=1.0); visit(f, g, spend={"Gemini": 20}); run(f, g, 15, tick=1.0)
    assert same["goal"] == 1988, same                                # twice, quickly after each other


@test
def farmed_while_you_were_in_the_game():
    g = Pretend(); g.v["Gemini"] = 675.0; g.rate["Gemini"] = 4 / 60
    f = farm([T("star", 2636, "Gemini"), T("gold", 5e12)])
    run(f, g, 900)
    visit(f, g, 480, {"Gemini": 528}, gain=True); run(f, g, 15, tick=1.0)
    assert abs(f.task()["goal"] - 2108) <= 5, f.task()


@test
def not_spending():
    g = Pretend(); g.v["Gemini"] = 675.0; g.rate["Gemini"] = 0
    f = farm([T("star", 2636, "Gemini"), T("gold", 5e12)])
    run(f, g, 300); g.v["Gemini"] = 100.0; run(f, g, 300)            # you weren't in the game
    assert f.task()["goal"] == 2636 and not lines(f)
    visit(f, g)
    real, looks = g.resource, []
    g.resource = lambda *a: (looks.append(1), 7.0 if len(looks) == 1 else real(*a))[1]       # one wrong reading
    run(f, g, 300)
    assert looks and f.task()["goal"] == 2636 and not lines(f)
    visit(f, g, spend={"Gemini": -50}); run(f, g, 300)
    assert f.task()["goal"] == 2636
    visit(f, g, spend={"Gemini": 30})                                # not readable at first: noticed later
    g.resource = real; g.blind.add("Gemini"); run(f, g, 30); g.blind.clear(); run(f, g, 60, tick=1.0)
    assert 2598 <= f.task()["goal"] <= 2606 and not f.told           # (that jump of 50 looked like a pace)


@test
def the_goal_you_type_counts():
    """You spent some and changed the goal yourself: not taken off a second time."""
    g = Pretend(); g.v["Gemini"] = 675.0; g.rate["Gemini"] = 0
    f = farm([T("star", 2636, "Gemini"), T("gold", 5e12)])
    run(f, g, 300)
    visit(f, g, spend={"Gemini": 528})
    f.set_tasks([T("star", 2108, "Gemini"), f.tasks[1]]); run(f, g, 300)
    assert f.task()["goal"] == 2108 and not lines(f)
    visit(f, g, spend={"Gemini": 47}); run(f, g, 300)
    assert f.task()["goal"] == 2061
    f.set_tasks([f.tasks[0], f.tasks[1], T("vein", 5000, "Beach Veins")])       # something else changed: still noticed
    visit(f, g, spend={"Gemini": 50}); run(f, g, 300)
    assert f.task()["goal"] == 2011


@test
def spending_what_a_later_task_needs():
    g = Pretend(); g.v["Beach Veins"] = 1000.0; g.v["Gemini"] = 100.0; g.rate["Gemini"] = 0
    f = farm([T("star", 500, "Gemini"), T("vein", 5000, "Beach Veins"), T("vein", 300, "Beach Veins", count="more"), T("ore", 9e6, "Tin"), T("gold", 5e12)])
    run(f, g, 200)
    assert f.at == 0 and set(f.have) == {"star/Gemini", "vein/Beach Veins", "ore/Tin", "gold/"}, f.have
    visit(f, g, spend={"Beach Veins": 400, "Tin": 1e6}); run(f, g, 30, tick=1.0)
    assert [t["goal"] for t in f.tasks] == [500, 4600, 300, 8e6, 5e12] and len(lines(f)) == 2, f.said
    used = g.uses; run(f, g, 600)                                    # and it doesn't look at those all the time
    assert g.uses - used < 80, g.uses - used
    visit(f, g, spend={"Beach Veins": 599}); run(f, g, 30, tick=1.0)
    assert f.tasks[1]["goal"] == 4001


@test
def spending_while_some_more_are_farmed():
    g = Pretend(); g.v["Gemini"] = 1000.0; g.rate["Gemini"] = 0
    f = farm([T("star", 20000, "Gemini", count="more"), T("gold", 5e12)])
    run(f, g, 200); g.v["Gemini"] += 300; run(f, g, 200)
    visit(f, g, spend={"Gemini": 1250}); run(f, g, 200)
    assert f.task()["goal"] == 20000 and 19600 <= f.left(f.task(), f.value) <= 19700 and "still count" in lines(f)[0]


@test
def spending_while_paused_or_closed():
    g = Pretend(); g.v["Gemini"] = 675.0; g.rate["Gemini"] = 0
    f = farm([T("star", 2636, "Gemini"), T("gold", 5e12)])
    run(f, g, 300)
    g.v["Gemini"] -= 100; f.used = g.t = g.t + 3000                  # paused: nothing was called at all
    run(f, g, 60)
    assert f.task()["goal"] == 2536
    g.v["Gemini"] += 40; run(f, g, 130)
    assert farming.Farm(print, print, f.path).have["star/Gemini"][0] == 615
    said = []
    n = farming.Farm(said.append, said.append, f.path)               # closed, spent, opened again
    n.said, n.told = said, []
    g.v["Gemini"] -= 100; g.t += 500; n.born = g.t; g.t += 5
    run(n, g, 60)
    assert n.task()["goal"] == 2436, said


@test
def gold_and_a_prestige():
    g = Pretend(); g.v["gold"] = 1e9; g.rate["gold"] = 0
    f = farm([T("gold", 5e9), T("level", 500)])
    run(f, g, 100); visit(f, g, spend={"gold": 4e8}); run(f, g, 60)
    assert f.task()["goal"] == 4.6e9
    visit(f, g, spend={"gold": 5e8, "level": 30}); run(f, g, 60)
    assert f.task()["goal"] == 4.6e9 and len(lines(f)) == 1
    visit(f, g, spend={"gold": 5e7}); run(f, g, 60)
    assert f.task()["goal"] == 4.55e9
    past(f); run(f, g, 60); visit(f, g, spend={"level": 30}); run(f, g, 60)
    assert f.task()["goal"] == 500


@test
def contract_points():
    g = Pretend()
    f = farm([T("contracts", 900, count="points", bombing="rainbow")])
    run(f, g, 60); visit(f, g, spend={"points": 200}); run(f, g, 60)
    assert f.task()["goal"] == 700 and not f.finished
    f = farm([T("contracts", 900, count="number", bombing="rainbow")])
    run(f, g, 60); g.c["number"] -= 5; visit(f, g); run(f, g, 60)
    assert f.task()["goal"] == 900 and not lines(f)


@test
def finished_or_done_tasks_keep_their_goal():
    g = Pretend(); g.v["Gemini"] = 675.0; g.rate["Gemini"] = 0
    f = farm([T("star", 600, "Gemini"), T("star", 700, "Gemini")])
    run(f, g, 60)
    assert f.at == 1
    visit(f, g, spend={"Gemini": 650}); run(f, g, 60)
    assert [t["goal"] for t in f.tasks] == [600, 50] and f.at == 1
    g.v["Gemini"] = 60.0; run(f, g, 200)
    assert f.finished and not f.have
    visit(f, g, spend={"Gemini": 40}); run(f, g, 2000)
    assert [t["goal"] for t in f.tasks] == [600, 50]
    g.v["Gemini"] = 3000.0; f = farm([T("star", 5000, "Virgo"), T("star", 2727, "Gemini")]); g.stars["Virgo"] = 60; g.v["Virgo"] = 0.0
    run(f, g, 60); visit(f, g, spend={"Gemini": 2900}); run(f, g, 60)          # more than its goal: still done when its turn comes
    assert f.tasks[1]["goal"] == 1


@test
def more_goals_keep_their_progress():
    left = lambda f: f.left(f.doing(), f.value)      # noqa: E731
    new = lambda *a: farm([T("star", 20000, "Gemini", count="more"), T("vein", 9e9, "Beach Veins"), *a])      # noqa: E731
    g = Pretend(); f = new(); g.rate["Gemini"] = 0
    run(f, g, 60); g.v["Gemini"] += 900; run(f, g, 120); assert left(f) == 19100
    a, b = f.tasks                                           # only its bombing changed: it goes on
    f.set_tasks([dict(a, bombing="auto", bomb="exp"), b]); run(f, g, 60)
    assert f.at == 0 and g.auto == "exp" and left(f) == 19100, left(f)
    g.v["Gemini"] += 100; run(f, g, 120); assert left(f) == 19000
    past(f); assert f.got == [1000, 0] and f.starts[0] is None and f.marks[0] == "skipped"
    run(f, g, 60); g.v["Gemini"] -= 1050                      # spent while something else is farmed: makes no difference
    f = farming.Farm(f.said.append if hasattr(f, "said") else print, print, f.path)       # nor does a restart
    a, b = f.tasks; f.set_tasks([b, a]); assert f.got == [0, 1000] and f.at == 0          # moved to right after the current task
    run(f, g, 60); past(f); run(f, g, 60); assert f.at == 1 and left(f) == 19000, (f.at, left(f))
    a = f.tasks[1]; f.set_tasks([f.tasks[0], dict(a, goal=5000)]); run(f, g, 60); assert left(f) == 5000     # another goal: from the start
    g.v["Gemini"] += 300; run(f, g, 120); assert left(f) == 4700
    a = f.tasks[1]; f.set_tasks([f.tasks[0], dict(a, item="Virgo")]); g.stars["Virgo"], g.v["Virgo"] = 60, 7.0
    run(f, g, 60); assert left(f) == 5000                      # another star, too
    f.rewind(); assert f.got == [0, 0] and f.starts == [None, None]


@test
def finished_more_goals_start_anew():
    g = Pretend(); g.rate["Gemini"] = 0; f = farm([T("star", 50, "Gemini", count="more"), T("vein", 9e9, "Beach Veins")])
    run(f, g, 60); g.v["Gemini"] += 20; run(f, g, 120); past(f); assert f.got == [20, 0]
    a, b = f.tasks; f.set_tasks([b, a]); run(f, g, 30); past(f); run(f, g, 60)
    g.v["Gemini"] += 30; run(f, g, 120); assert f.finished and f.got == [0, 0] and f.marks == ["skipped", "done"], (f.got, f.marks)
    d = json.load(open(f.path)); del d["got"]; json.dump(d, open(f.path, "w"))          # a list saved by an older version
    assert farming.Farm(print, print, f.path).got == [0, 0]


# ---------------------------------------------------------------- moving tasks around (Dylan, Dec 29)
def look(f, item):
    return next(t for t in f.summary()["tasks"] if t["task"]["item"] == item)


def names(f):
    return [t["item"] or t["kind"] for t in f.tasks]


def index(f, item):
    return names(f).index(item)


@test
def flipping_keeps_progress_and_pace():
    for count, goal in (("total", 100_000), ("more", 90_000)):
        g = Pretend(); g.v["Beach Veins"] = 1000.0
        f = farm([T("vein", goal, "Beach Veins", 50, count=count), T("ore", 9e9, "Lapis", 43)])
        run(f, g, 1800); before = look(f, "Beach Veins"); was = g.v["Beach Veins"]
        assert before["part"] > .015 and before["eta"] and before["span"] in ("29 min", "30 min"), before
        f.make_current(index(f, "Lapis"))
        assert names(f) == ["Lapis", "Beach Veins"] and f.at == 0 and f.marks == ["", ""] and not f.finished
        parked = look(f, "Beach Veins")
        assert {k: parked[k] for k in ("part", "left", "eta", "span")} == {k: before[k] for k in ("part", "left", "eta", "span")}, (before, parked)
        run(f, g, 1200); assert g.fl == 43 and 0 <= look(f, "Beach Veins")["part"] - before["part"] < .001 and look(f, "Lapis")["eta"]
        f = farming.Farm(print, print, f.path) if count == "more" else f        # a restart makes no difference
        f.make_current(index(f, "Beach Veins")); assert names(f) == ["Beach Veins", "Lapis"]
        run(f, g, 20); now = look(f, "Beach Veins")
        assert g.fl == 50 and g.v["Beach Veins"] - was < 30 and 0 <= now["part"] - before["part"] < .001, (before, now)
        assert "1.0 per second" in f.estimate(g.t) and "at its last pace" in f.estimate(g.t), f.estimate(g.t)
        g.rate["Beach Veins"] = 3.0                                    # and then it goes over to the new one
        run(f, g, 300); assert 1.3 < f.rate < 2.7 and "last pace" not in f.estimate(g.t), f.rate
        run(f, g, 900); assert abs(f.rate - 3) < .1, f.rate


@test
def every_place_in_the_list():
    g = Pretend(); g.stars = {"Gemini": 60}; mk = lambda: farm([T("ore", 9e9, "Lapis", 43), T("vein", 9e9, "Beach Veins", 50), T("ore", 9e9, "Tin", 18), T("gold", 9e12)])      # noqa: E731
    f = mk(); run(f, g, 60); ids = dict(zip(names(f), f.ids)); assert len(set(f.ids)) == 4
    n = g.travels; start = f.start
    assert not f.place(3, 1) and names(f) == ["Lapis", "gold", "Beach Veins", "Tin"]                  # the current one carries on
    assert not f.place(1) and names(f) == ["Lapis", "Beach Veins", "Tin", "gold"] and f.ready and f.start == start
    run(f, g, 60); assert g.travels == n
    assert f.place(0, 2) and names(f) == ["Beach Veins", "Lapis", "Tin", "gold"] and f.at == 0         # dragged down: the next takes over
    run(f, g, 60); assert g.fl == 50
    assert f.place(3, 0) and names(f) == ["gold", "Beach Veins", "Lapis", "Tin"]                       # above it = into its slot
    assert dict(zip(names(f), f.ids)) == ids
    past(f); past(f); assert f.at == 2 and f.marks == ["skipped", "skipped", "", ""]
    assert f.make_current(0) and names(f) == ["Beach Veins", "gold", "Lapis", "Tin"] and f.at == 1 and f.marks == ["skipped", "", "", ""]
    assert not f.place(0, 3) and names(f) == ["gold", "Lapis", "Beach Veins", "Tin"] and f.at == 0 and not any(f.marks)
    assert not f.remove(1) and names(f) == ["gold", "Beach Veins", "Tin"]
    assert f.remove(0) and names(f) == ["Beach Veins", "Tin"] and f.on and f.at == 0
    past(f); assert f.remove(1) and names(f) == ["Beach Veins"] and f.finished and not f.on            # what's over doesn't start by itself
    assert f.make_current(0) and not f.finished and not f.on and f.marks == [""]
    f.switch(True); run(f, g, 60); assert f.at == 0 and g.fl == 50 and f.ready
    f.remove(0); assert f.tasks == [] and not f.on and not f.finished and f.summary()["tasks"] == [] and all(getattr(f, k) == [] for k in farming.ROW)


@test
def skipping_both_ways():
    g = Pretend(); mk = lambda: farm([T("ore", 9e9, "Lapis", 43), T("vein", 9e9, "Beach Veins", 50), T("ore", 9e9, "Tin", 18)])      # noqa: E731
    f = mk(); run(f, g, 60); assert f.skip_to == "next" and f.skip() and names(f) == ["Beach Veins", "Lapis", "Tin"] and f.at == 0 and not any(f.marks)
    f.skip(); assert names(f) == ["Lapis", "Beach Veins", "Tin"]                                      # back and forth
    f.set_skip_to("bottom"); f.skip(); assert names(f) == ["Beach Veins", "Tin", "Lapis"]
    assert farming.Farm(print, print, f.path).skip_to == "bottom" and f.summary()["skip_to"] == "bottom"
    f = farm([T("gold", 9e12)]); assert not f.can_skip() and not f.skip() and f.at == 0 and not f.finished


@test
def a_finished_one_again():
    g = Pretend(); f = farm([T("vein", 300, "Beach Veins", 50, count="more"), T("ore", 9e9, "Lapis", 43)])
    run(f, g, 900, lambda: f.at == 1); s = look(f, "Beach Veins"); assert s["mark"] == "done" and "part" not in s and s["span"]
    assert f.make_current(0) and f.at == 0 and names(f) == ["Beach Veins", "Lapis"] and f.got == [0, 0] and f.spans[0] == 0
    run(f, g, 100); assert f.at == 0 and 0 < look(f, "Beach Veins")["part"] < .5                      # 300 more from here
    f.repeat = True; past(f); past(f); assert f.at == 0 and f.got == [0, 0] and not any(f.marks) and f.spans == [0, 0] and f.paces[0]


@test
def moving_while_a_stand_in_is_farmed():
    f, g = star_list(5000); run(f, g, 300); assert f.sub == 2 and look(f, "Aries")["meanwhile"]
    run(f, g, 600); f.place(2); run(f, g, 60)                    # Aries goes to the bottom: Virgo comes first now
    assert names(f) == ["Scorpio", "Beach Veins", "Virgo", "Aries"] and f.at == 0 and f.doing()["item"] == "Virgo" and g.fl == 23
    f.make_current(3); run(f, g, 60); assert f.at == 0 and f.sub is None and g.fl == 8 and look(f, "Aries")["part"] > 0
    f.make_current(1); run(f, g, 60); assert f.task()["item"] == "Scorpio" and f.doing()["item"] == "Aries"
    f.remove(1); run(f, g, 60); assert f.task()["item"] == "Scorpio" and f.doing()["item"] == "Virgo"
    assert not f.told


@test
def contracts_parked_and_back():
    g = Pretend(); f = farm([T("contracts", 50, count="done", bombing="rainbow"), T("ore", 9e9, "Lapis", 43)])
    run(f, g, 4000); s = f.summary()["tasks"][0]; assert g.ticked and int(s["got"]) >= 3, s
    f.skip(); run(f, g, 60); assert not g.ticked and g.fl == 43 and f.summary()["tasks"][1]["got"] == s["got"]
    f.skip(); run(f, g, 60); assert g.ticked and f.summary()["tasks"][0]["got"] == s["got"]


@test
def spending_while_parked():
    g = Pretend(); g.rate["Gemini"] = .5; f = farm([T("star", 2100, "Gemini"), T("ore", 9e9, "Lapis", 43)])
    run(f, g, 1500); part = look(f, "Gemini")["part"]; f.skip(); run(f, g, 60)
    visit(f, g, spend={"Gemini": 400}); run(f, g, 120)
    assert f.tasks[1]["goal"] == 1700 and look(f, "Gemini")["part"] == round(450 / 1700, 4) < part, (f.tasks[1], part, look(f, "Gemini"))


@test
def lists_saved_before_this():
    old = {"on": True, "repeat": False, "at": 2, "finished": False, "owe_untick": False, "climbing": False, "worked": True,
           "tasks": [T("vein", 15000, "Valley Veins", count="more"), T("star", 3226, "Virgo"), T("star", 20000, "Gemini"), T("star", 20000, "Capricorn", count="more")],
           "marks": ["skipped", "done", "", ""], "starts": [None, None, 95, None], "got": [0, 0, 0, 34], "have": {"star/Gemini": [1317, 5.0, None]}}
    path = os.path.join(TMP, "old.json"); json.dump(old, open(path, "w"))
    f = farming.Farm(print, print, path)
    assert f.at == 2 and f.on and f.marks == old["marks"] and f.starts == old["starts"] and f.got == old["got"] and f.ids == [1, 2, 3, 4] and f.skip_to == "next"
    s = f.summary()["tasks"]; assert s[2]["value"] == "1,317" and s[2]["part"] == .0659 and s[3]["got"] == "34" and s[3]["left"] == "19,966", s
    f.remove(3); f.set_tasks(f.tasks + [T("gold", 9e12)]); assert f.ids == [1, 2, 3, 5]             # a number is never used again
    f.save(); assert farming.Farm(print, print, path).ids == [1, 2, 3, 5]


def main():
    bad = 0
    for t in tests:
        try:
            t()
        except Exception as e:
            bad += 1
            tb = e.__traceback__
            while tb.tb_next:
                tb = tb.tb_next
            print(f"FAILED {t.__name__}: {type(e).__name__} {e} (line {tb.tb_lineno} of {os.path.basename(tb.tb_frame.f_code.co_filename)})")
    print(f"{len(tests) - bad} of {len(tests)} right")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
