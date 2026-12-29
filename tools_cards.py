"""Learns what the names on the Stargazing cards look like -> readers_cards.npz. Run after a new star was discovered or an upgrade
unlocked: save pictures of the menu (stargazing_stars@c*.png, stargazing_upgrades@c*.png) in hits/menu_pictures and add to IN what they show.
python tools_cards.py [folder of menu pictures]"""
import glob, json, os, sys
ARG = sys.argv[1] if len(sys.argv) > 1 else None       # (the next line changes sys.argv)
import cv2, numpy as np      # noqa: E402
import event_collector as ec, stargaze as g, tools_fingerprints as tf      # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
IN = {"stargazing_stars@c0": ["Aries", "Taurus"], "stargazing_stars@c1": ["Gemini", "Cancer"], "stargazing_stars@c2": ["Leo", "Virgo"],
      "stargazing_stars@c3": ["Libra", "Scorpio"], "stargazing_stars@c4": [None, "Sagittarius", "Capricorn"], "stargazing_stars@c5": [None, "Aquarius"],
      "stargazing_upgrades@c0": ["Upgrade Telescope", "Auto-catch Stars", "Star Spawn Rate"],
      "stargazing_upgrades@c1": [None, "Double Star Chance", "Super Star Spawn Rate"], "stargazing_upgrades@c2": ["Star Supernova Chance"]}
CANVAS = (368, 45, 2.0308398950131235)       # (the menu recolours the bar the layout is found by)
# Pixel letters look a little different in a smaller window (Dec 29: "Gemini" wasn't recognised on the laptop). tests/star_names_1540.png
# has names cut out of its pictures, 40 px a row: [name, height, width] of each row is in the .json. Every other row of a name is learned.
SMALL, SMALL_S = os.path.join(HERE, "tests", "star_names_1540"), 1.46982


class Cut:                                                   # a Layout for a picture that is just the field
    def __init__(self, img):
        self.s, self.size = SMALL_S, (0, 0, img.shape[1], img.shape[0])

    def box(self, _):
        return self.size


def small():
    """-> {name: [its characters in each row, ...]}"""
    img, out = cv2.imread(SMALL + ".png"), {}
    with open(SMALL + ".json", encoding="utf-8") as f:
        for i, (n, h, w) in enumerate(json.load(f)):
            cut = img[40 * i:40 * i + h, :w]
            out.setdefault(n, []).append(g.cells(cut, Cut(cut), None, 2))
    return out


def learn_small():
    return {n + "@1540": np.mean(v[::2], 0).round().astype(np.uint8) for n, v in small().items()}


if __name__ == "__main__":
    pics, out, L = ARG or os.path.join(HERE, "hits", "menu_pictures"), {}, ec.Layout(CANVAS)
    for pic, names in IN.items():
        img, tab = cv2.imread(os.path.join(pics, pic + ".png")), pic.split("_")[1].split("@")[0]
        found = g.tops(img, L, tab)
        assert len(found) == len(names), (pic, found)
        for (y, _), n in zip(found, names):
            if n:
                x0, x1, m, h = g.PARTS[tab]["name"]
                out[n] = np.array(g.cells(img, L, (x0, y + m - h, x1, y + m + h), 2))
                assert len(out[n]) == len(n.replace(" ", "")), (n, len(out[n]))
    np.savez_compressed(g.NAMES, **out, **learn_small())
    print(len(out), "names learned")
    # the two tabs' buttons: only while the other tab is showing
    P = {t: [cv2.imread(f) for f in sorted(glob.glob(os.path.join(pics, f"stargazing_{t}@c*.png")))] for t in ("stars", "upgrades")}
    with open(os.path.join(HERE, "menus_fp.json"), encoding="utf-8") as f:
        d = json.load(f)
    for tab, other, x in (("stars", "upgrades", 1260), ("upgrades", "stars", 1378)):
        cx, cy = g.S(x, 1016)
        fp, near = tf.pick([(i, L) for i in P[other]], [(cx - 17, cy - 17, cx + 17, cy + 17)], P[tab], 14)
        d["buttons"]["sg_" + tab] = {"tap": [round(cx, 1), round(cy, 1)], "pts": fp}
        print("sg_" + tab, f"the other look matches {near:.0%}")
    with open(os.path.join(HERE, "menus_fp.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(d).replace(']], "', ']],\n"').replace(']]}, "', ']]},\n"') + "\n")
