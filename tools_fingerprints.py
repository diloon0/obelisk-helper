"""Makes menus_fp.json from saved pictures of the menus (hits/menu_catalog_*). Developer tool.

    python tools_fingerprints.py <picture folder> [name ...]      (only these screens and buttons anew; else everything)

Pictures are named <screen>.png or <screen>@<anything>.png: several pictures of a screen make sure only
pixels that stay the same are used. A pixel is a candidate when a small patch around it is one flat
colour (so a fraction of a pixel's shift does no harm) in every picture of the screen. From those, the
ones that tell the screen from every other screen are picked, always helping the closest rival first.
"""
import glob, json, os, sys
import numpy as np
import cv2
sys.argv, ARGS = [sys.argv[0], "--no-lock"], sys.argv[1:]
import event_collector as ec      # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
N, FLAT, STEP = 24, 2, 3            # pixels per screen; patch half size and grid step in capture px
S = lambda x, y: (164 + (x / .42 - 369) / 2.042, 63 + (y / .42 - 45) / 2.042)      # noqa: E731  (42 % picture -> reference)
HEAD, FOOT = (*S(748, 105), *S(1460, 133)), (*S(748, 764), *S(1460, 818))
# Contracts without anything that changes from contract to contract: its number, the points, the tick, the reward,
# the bar's picture and the progress bar (Dec 23: an almost empty bar made the menu unrecognisable)
CFIX = [(*S(*a), *S(*b)) for a, b in (((748, 105), (1040, 133)), ((1166, 105), (1184, 133)), ((1292, 105), (1460, 133)),
                                      ((862, 156), (915, 262)), ((962, 150), (1025, 188)), ((1290, 150), (1346, 190)))]
MAIN, WIN = (*S(780, 118), *S(1160, 740)), (*S(224, 104), *S(676, 134))
RES, RX, FX = (*S(250, 120), *S(650, 154)), (*S(422, 768), *S(478, 810)), (*S(424, 736), *S(476, 772))
SKILL = (*S(1364, 146), *S(1460, 235))
MINE = (*S(706, 392), *S(740, 502))
ZONES = {"home": [MAIN], "mine": [MINE], "store": [HEAD, (*S(1300, 200), *S(1458, 800))], "workshop": [HEAD, (*S(752, 768), *S(830, 814))], "skilltree": [SKILL],
         "challenges": [HEAD], "contracts": CFIX, "floors": [WIN, FX], "floors_w1": [WIN, FX],
         "craft": [HEAD, FOOT], "upgrades": [HEAD, FOOT], "sell": [HEAD, FOOT]}
B = 21                              # half size of a button's fingerprint area, reference px


FILES = {}                          # screen -> the names of its pictures, in the order of pictures()


def pictures(folder):
    out = {}
    for f in sorted(glob.glob(os.path.join(folder, "*.png"))):
        if "@parsec" in f:                 # another size: only for testing
            continue
        im = cv2.imread(f)
        FILES.setdefault(os.path.basename(f)[:-4].split("@")[0], []).append(os.path.basename(f)[:-4])
        cv = ec._find_mauve(im) or (369, 45, 2.041994750656168)
        out.setdefault(os.path.basename(f)[:-4].split("@")[0], []).append((im, ec.Layout(cv)))
    return out


def candidates(pics, zones):
    im, L = pics[0]
    pts = np.array([(x, y) for z in zones for x0, y0, x1, y1 in [L.box(z)]
                    for y in range(y0 + 4, y1 - 4, STEP) for x in range(x0 + 4, x1 - 4, STEP)])
    ok = np.ones(len(pts), bool)
    col = im[pts[:, 1], pts[:, 0]].astype(int)
    x0, y0 = pts.min(0) - 8
    x1, y1 = pts.max(0) + 9
    pts = pts - (x0, y0)
    for im, _ in pics:
        im = im[y0:y1, x0:x1]
        lo = cv2.erode(im, np.ones((2 * FLAT + 1,) * 2, np.uint8))
        hi = cv2.dilate(im, np.ones((2 * FLAT + 1,) * 2, np.uint8))
        a, b = lo[pts[:, 1], pts[:, 0]].astype(int), hi[pts[:, 1], pts[:, 0]].astype(int)
        ok &= (np.abs(a - col).max(-1) <= 12) & (np.abs(b - col).max(-1) <= 12)
    if zones == [MINE]:             # only the buttons themselves: the gaps between them show the floor's scenery
        r = col[:, 2]
        ok &= ((r > 110) & (col[:, :2].max(1) < 75)) | (col.min(1) > 190)
    return pts[ok] + (x0, y0), col[ok]


def pick(pics, zones, rivals, n=N):
    """-> (points in reference coordinates + colour, the share of them the closest rival matches)."""
    size = pics[0][0].shape                                   # pictures of another size can't be laid over these
    pics, rivals = [p for p in pics if p[0].shape == size], [im for im in rivals if im.shape == size]
    pts, col = candidates(pics, zones)
    L = pics[0][1]
    if len(pts) < n:
        return None, 1.0
    differs = np.array([np.abs(im[pts[:, 1], pts[:, 0]].astype(int) - col).max(-1) > 60 for im in rivals]).astype(float)
    spread = np.zeros(len(pts))
    chosen, got = [], np.zeros(len(rivals))
    for _ in range(n):
        need = np.exp(-(got - got.min()) * 1.5)               # the rivals least told apart so far count most
        v = need @ differs - spread
        v[chosen] = -1e9
        i = int(np.argmax(v))
        chosen.append(i)
        got += differs[:, i]
        d = np.abs(pts - pts[i]).max(-1)
        spread += np.where(d < 16, .6, np.where(d < 40, .2, 0))    # not all in one place
    out = [[round(164 + (x - L.x0) / L.s, 2), round(63 + (y - L.y0) / L.s, 2), *map(int, c)]
           for (x, y), c in zip(pts[chosen], col[chosen])]
    return out, 1 - got.min() / n


def main():
    P = pictures(ARGS[0])
    d, bad = {"screens": {}, "buttons": {}}, []
    only = ARGS[1:]
    for n in [n for n in only if n in P] or ([] if only else P):
        rivals = [im for m in P if m not in (n, "mine") for im, _ in P[m]]
        if n in ("home", "mine"):          # the windows over the mine leave the Main menu showing beside them
            rivals = [im for m in P if m.startswith(("floors", "resources")) == (n == "mine") and m not in ("home", "mine") for im, _ in P[m]]
        z = ZONES.get(n) or ([RES, RX] if n.startswith("resources") else [FOOT])
        fp, near = pick(P[n], z, rivals)
        if fp is None or near > .65:
            bad.append((n, near))
        if fp:
            d["screens"][n] = fp
            print(f"{n:24} closest other screen matches {near:.0%}")
    if only:
        with open(os.path.join(HERE, "menus_fp.json"), encoding="utf-8") as f:
            old = json.load(f)
        d = {"screens": {**old["screens"], **d["screens"]}, "buttons": old["buttons"]}
    im, L = P["home"][0]
    any_other = [i for m in P if m != "home" and not m.startswith(("floors", "resources")) for i, _ in P[m]]

    def but(name, pics, x, y, half=B, n=12, rivals=None):
        if only and name not in only:
            return
        cx, cy = S(x, y)
        fp, _ = pick(pics, [(cx - half, cy - half, cx + half, cy + half)], rivals or [np.zeros_like(im)], n)
        if fp is None:
            bad.append((name, "button")); return
        d["buttons"][name] = {"tap": [round(cx, 1), round(cy, 1)], "pts": fp}
    for n, x, y in (("drones", 926, 182), ("store", 835, 264), ("workshop", 926, 264), ("skilltree", 1017, 264),
                    ("challenges", 1107, 264), ("cards", 835, 346), ("pets", 926, 346), ("construct", 1017, 346),
                    ("stargazing", 1107, 346), ("archaeology", 835, 427), ("craft", 835, 554), ("upgrades", 926, 554),
                    ("sell", 1017, 554), ("contracts", 1107, 554)):
        but(n, P["home"], x, y, rivals=any_other)
    but("menu_x", P["contracts"], 1157, 843, 17, rivals=[i for i, _ in P["home"]])
    but("contract_up", P["contracts"], 945.5, 243.5, 9, 10, rivals=[i for m in P if m != "contracts" for i, _ in P[m]])
    but("floors_x", P["floors"], 449, 754, 19, rivals=[i for i, _ in P["home"]])
    but("resources_x", P["resources"], 449, 788, 17, rivals=[i for i, _ in P["home"]])
    but("floors", P["home"], 723, 406, 13, rivals=[i for i, _ in P["floors"]])
    but("resources", P["home"], 710, 77, 11, rivals=[i for i, _ in P["resources"]])
    but("world1", P["floors"], 522, 118, 9, 8, rivals=[i for i, _ in P["floors_w1"]])
    but("world2", P["floors_w1"], 563, 118, 9, 8, rivals=[i for i, _ in P["floors"]])
    for n, x, src in (("res_bag", 366, "resources_w1"), ("res_w1", 412, "resources"), ("res_w2", 457, "resources"), ("res_star", 593, "resources")):
        but(n, P[src], x, 136, 13, 10, rivals=[i for i, _ in P[{"res_bag": "resources", "res_w1": "resources_w1", "res_w2": "resources_w2", "res_star": "resources_star"}[n]]])
    # Cloud: Upload is red, orange while it asks, dark while it's busy
    but("cloud", P["home"], 898.8, 698.9, rivals=any_other)
    C = {n: [p for p, f in zip(P["cloud"], FILES["cloud"]) if (n in f)] for n in ("asking", "auto_off")}
    red = [p for p, f in zip(P["cloud"], FILES["cloud"]) if "asking" not in f]
    ticked = [p for p, f in zip(P["cloud"], FILES["cloud"]) if f in ("cloud", "cloud@auto_on")]
    but("cloud_upload", red, 1221.4, 509.9, rivals=[i for i, _ in C["asking"]])
    but("cloud_confirm", C["asking"], 1221.4, 509.9, rivals=[i for i, _ in red])
    but("cloud_auto", ticked, 984.5, 586.3, 13, 10, rivals=[i for i, _ in C["auto_off"]])
    save(d, bad, P)


def save(d, bad, P):
    with open(os.path.join(HERE, "menus_fp.json"), encoding="utf-8") as f:      # the event's are made by tools_gifts.py, sg_ by tools_cards.py, stats by tools_stats.py
        for part, old in json.load(f).items():
            d[part].update({k: v for k, v in old.items() if k.startswith(("event", "sg_", "stats", "offline", "gained")) and k not in d[part]})
    with open(os.path.join(HERE, "menus_fp.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(d).replace(']], "', ']],\n"').replace(']]}, "', ']]},\n"') + "\n")
    print("screens", len(d["screens"]), "buttons", len(d["buttons"]), "TOO WEAK:" if bad else "all distinct", bad or "", sum(map(len, P.values())), "pictures")


if __name__ == "__main__":
    main()
