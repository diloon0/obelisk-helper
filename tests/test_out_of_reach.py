"""A card's button is only tapped well inside the page: the game ignores taps close to the bar at the bottom (Libra, Dec 30).
Pretend page with the real one's sizes, no pictures needed.   python tests/test_out_of_reach.py"""
import os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import event_collector as ec, navigate, steps, stargaze as g      # noqa: E402

steps.record, steps.picture = lambda *a: None, lambda *a, **k: None
L = ec.Layout((161, 46, 1.4698))
NAMES = {t: [n for n in g.TAB if g.TAB[n] == t] for t in g.VIEW}
FIRST = {"stars": 534.0, "upgrades": 373.0}                  # the first card's button with the page at its top, and
LAST = {"stars": 323.0, "upgrades": 427.0}                   # the last one's with the page at its end (both measured, Dec 30)
DEAD = 850                                                   # taps lower than this do nothing


class Game:
    def __init__(self, tab, at, stuck=False):
        self.tab, self.at, self.stuck, self.taps, self.level, self.asks = tab, at, stuck, [], dict.fromkeys(g.TAB, 3), None
        self.end = (len(NAMES[tab]) - 1) * g.PITCH[tab] + FIRST[tab] - LAST[tab]

    def wheel(self, x, y, n):
        if not self.stuck or abs(n) == navigate.Nav.WHEEL or n == 12:
            self.at = max(0.0, min(self.end, self.at - n * g.NOTCH))

    def cards(self, img, L_, tab, asking=False):
        out = []
        for i, n in enumerate(NAMES[tab]):
            y = FIRST[tab] + i * g.PITCH[tab] - self.at
            if g.VIEW[tab][0] < y + g.PARTS[tab]["level"][2] and y + g.BUTTON[tab] < g.VIEW[tab][1] and (n == self.asks) == asking:
                lv = self.level[n]
                out.append({"name": n, "level": lv, "most": 20, "have": 9e9, "price": g.price(n, lv + 1), "lit": True, "y": round(y, 1)})
        return out

    def tap(self, x, y, hold=.05):
        self.taps.append(y)
        y = (y - L.pt(0, 0)[1]) / L.s
        if y > DEAD:
            return
        for asking in (False, True):
            for c in self.cards(None, L, self.tab, asking):
                if c["y"] < y < c["y"] + g.BUTTON[self.tab]:
                    if self.tab == "upgrades" and not asking:
                        self.asks = c["name"]
                    else:
                        self.level[c["name"]] += 1
                        self.asks = None
                    return
        raise AssertionError("tapped beside a button")


def nav(tab, at, **k):
    game = Game(tab, at, **k)
    g.cards = game.cards
    n = navigate.Nav(game, 0, L)
    n.star_tab, n.SETTLE, n.ORANGE = lambda t: t == tab, .005, .02
    return n, game


ec.look = lambda top, read, boxes=None: read(None)
for tab, names in NAMES.items():
    for name in names:
        for at in (0, 130, 777, 5000):                       # wherever the page was left
            n, game = nav(tab, min(at, Game(tab, 0).end))
            got, c = n.buy(name, 4)
            assert got == "bought" and [k for k, v in game.level.items() if v == 4] == [name], (tab, name, at, got, c)
            assert len(game.taps) == (1 if tab == "stars" else 2), game.taps
# a page that won't scroll any further to it: not tapped at all
n, game = nav("stars", 0.0, stuck=True)
bad = [name for name in NAMES["stars"] if n.buy(name, 4)[0] == "lost"]
assert bad and all(game.level[b] == 3 for b in bad), bad
print("buttons close to the bar: scrolled further in first, all right")
