"""The Stargazing cards: names, levels, prices and counts read right at every window size, never a wrong one, and the price tables.
python tests/test_stargaze.py [folder of menu pictures]"""
import os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "hits", "menu_pictures")
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import event_collector as ec, stargaze as g, tools_cards      # noqa: E402

# checked by eye, Dec 28: name -> level, most, have, price, lit
WANT = {"Aries": (12, 20, 273, 1746, 0), "Taurus": (5, 20, 29, 366, 0), "Gemini": (15, 20, 12, 3411, 0), "Cancer": (2, 20, 1381, 375, 1),
        "Leo": (1, 3, 253, 10000, 0), "Virgo": (10, 25, 10, 2235, 0), "Libra": (2, 20, 40, 375, 0), "Scorpio": (16, 50, 2984, 1221, 1),
        "Sagittarius": (2, 15, 264, 625, 0), "Capricorn": (1, 20, 82, 300, 0), "Aquarius": (1, 10, 0, 3000, 0),
        "Upgrade Telescope": (11, 23, 111, 500, 0), "Auto-catch Stars": (4, 15, 111, 10, 1), "Star Spawn Rate": (15, 20, 170180, 184741, 0),
        "Double Star Chance": (9, 20, 111, 25, 1), "Super Star Spawn Rate": (11, 20, None, 110595, 0), "Star Supernova Chance": (1, 20, 15706, 65000, 0)}
for k in (1, .85, .677, 1.25):
    seen, unclear = set(), 0
    for pic, names in tools_cards.IN.items():
        im, tab = cv2.imread(os.path.join(PICS, pic + ".png")), pic.split("_")[1].split("@")[0]
        im = im if k == 1 else cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
        for c in g.cards(im, ec.Layout(tuple(v * k for v in tools_cards.CANVAS)), tab):
            if c["name"] is None:
                unclear += 1
                continue
            assert c["name"] in names, (k, pic, c)
            seen.add(c["name"])
            for a, b in zip((c["level"], c["most"], c["have"], c["price"], int(c["lit"])), WANT[c["name"]]):
                unclear += a is None
                assert a is None or b is None or a == b, (k, pic, c)       # unclear is allowed, wrong never
    print("size", k, "names", len(seen), "of", len(WANT), "unclear", unclear)
    assert len(seen) == len(WANT) and unclear <= (0 if k == 1 else 2), k

# --- prices: the game's own next prices agree with the table
for n, (lv, most, _, p, _) in WANT.items():
    assert g.agrees(n, lv + 1, p), (n, lv + 1, p, g.price(n, lv + 1))
assert not g.agrees("Scorpio", 17, 1400) and not g.agrees("Scorpio", 17, None) and not g.agrees("Leo", 6, 1)
# some of the wiki's rows (read Dec 28)
assert [g.price("Aries", v) for v in (2, 3, 4, 13, 20, 28)] == [150, 188, 234, 1746, 8327, 49631]
assert [g.price("Scorpio", v) for v in (3, 11, 17, 30, 52)] == [173, 528, 1221, 7510, 162549]
assert [g.price("Aquarius", v) for v in (2, 6, 25)] == [3000, 11525, 6887571] and g.price("Leo", 5) == 270000
assert [abs(g.price("Star Spawn Rate", v) - w) < 9 for v, w in ((4, 12695), (11, 60540), (19, 360820))] == [True] * 3
assert g.pay("Super Star Spawn Rate", 12) == "Cloud Veins" and g.pay("Star Spawn Rate", 16) == "Space Veins"
assert g.cost("Scorpio", 14, 18) == {"Scorpio": 4609} and g.cost("Cancer", 2, 9) == {"Cancer": 5653}
assert g.cost("Star Spawn Rate", 14, 16) == {"Super Stars": 50, "Space Veins": 184741} and g.cost("Scorpio", 16, 18, 1222) == {"Scorpio": 2626}
assert g.cost("Leo", 1, 9) is None and g.last("Leo", 3) == 3 and g.pay("Leo", 6) is None
# an upgrade's button after the first tap: orange, waiting for the second
for k in (1, .85, .677, 1.25):
    im = cv2.imread(os.path.join(PICS, "stargazing_upgrades@confirm.png"))
    if k != 1:
        im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    x, y, s = tools_cards.CANVAS
    L = ec.Layout((x * k, y * k, s * k))
    ask = g.cards(im, L, "upgrades", True)
    assert [(c["name"], c["level"], c["price"]) for c in ask] == [("Super Star Spawn Rate", 11, 110595)], (k, ask)
    assert "Super Star Spawn Rate" not in [c["name"] for c in g.cards(im, L, "upgrades")]
    for p in ("stargazing_stars@c1", "stargazing_upgrades@c1"):
        assert not k == 1 or not g.cards(cv2.imread(os.path.join(PICS, p + ".png")), L, p.split("_")[1].split("@")[0], True)
print("stargazing cards and prices: all right")
