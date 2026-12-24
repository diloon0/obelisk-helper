"""Makes the event's fingerprints for menus_fp.json from saved pictures, and the gift box's for gifts.py. Developer tool.

    python tools_gifts.py <folder>      with  event/*.png (Fight tab), other/*.png (another event tab), up/*.png (the
                                        enemy drop-down open), home/*.png, gift.png, all the same size; rivals/*.png any size
"""
import glob, json, os, sys
import numpy as np
import cv2
sys.argv, ARGS = [sys.argv[0], "--no-lock"], sys.argv[1:]
import event_collector as ec      # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def load(folder, name):
    out = []
    for f in sorted(glob.glob(os.path.join(folder, name))):
        im = cv2.imread(f)
        out.append((im, ec.Layout(ec._find_mauve(im) or (369, 45, 2.041994750656168))))
    return out


def flat(im, r):
    k = np.ones((2 * r + 1,) * 2, np.uint8)
    return cv2.dilate(im, k).astype(int), cv2.erode(im, k).astype(int)


def make(pics, boxes, rivals, n, r=2, tol=12):
    """n points inside `boxes` (reference px): one flat colour in every picture, and unlike the rivals'."""
    im, L = pics[0]
    boxes = [L.box(b) for b in boxes]
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    ok, col = np.zeros((y1 - y0, x1 - x0), bool), im[y0:y1, x0:x1].astype(int)
    for a, b, c, d in boxes:
        ok[b - y0:d - y0, a - x0:c - x0] = True
    for p, _ in pics:
        hi, lo = flat(p[y0:y1, x0:x1], r)
        ok &= (np.abs(hi - col).max(-1) <= tol) & (np.abs(lo - col).max(-1) <= tol)
    ys, xs = np.nonzero(ok)
    print("  candidates", len(xs), end=" ")
    col = col[ys, xs]
    ref = np.stack([164 + (xs + x0 - L.x0) / L.s, 63 + (ys + y0 - L.y0) / L.s], 1)
    D = []
    for im2, L2 in rivals:
        q = np.array([L2.pt(*p) for p in ref])
        D.append(np.abs(im2[q[:, 1], q[:, 0]].astype(int) - col).max(-1) > 60)
    D = np.array(D).astype(float)
    got, spread, chosen = np.zeros(len(D)), np.zeros(len(ref)), []
    for _ in range(n):
        v = np.exp(-(got - got.min()) * 1.5) @ D - spread
        v[chosen] = -1e9
        i = int(np.argmax(v))
        chosen.append(i)
        got += D[:, i]
        d = np.abs(ref - ref[i]).max(-1)
        spread += np.where(d < 4, .8, np.where(d < 14, .3, 0)) * len(D) / 10
    print("closest rival matches", f"{1 - got.min() / n:.0%}")
    return [[round(float(ref[i][0]), 2), round(float(ref[i][1]), 2), *map(int, col[i])] for i in chosen]


def main():
    d = ARGS[0]
    P = {k: load(os.path.join(d, k), "*.png") for k in ("event", "other", "up", "home", "rivals")}
    im, L = P["home"][0]                     # the Event button is told from a mine without it: any plain colour
    P["plain"] = [(np.full_like(im, c), L) for c in ((0, 0, 0), (160, 220, 250), (80, 110, 190), (200, 200, 200), (120, 60, 100), (60, 120, 60))]
    f = os.path.join(HERE, "menus_fp.json")
    with open(f, encoding="utf-8") as fh:
        j = json.load(fh)
    def around(x, y, h):
        return [(x - h, y - h, x + h, y + h)]
    print("event")
    zones = [*around(1034.5, 178, 17), *around(1500.6, 178, 17), (1000, 968, 1530, 994)]      # both red buttons on top, the tabs' names
    j["screens"]["event"] = make(P["event"] + P["other"], zones, P["rivals"] + P["home"], 24)
    for name, k, x, y, h, rivals in (("event", "home", 825.6, 741.3, 26, "plain"), ("event_fight", "other", 1058.4, 949.5, 18, "event"),
                                     ("event_panel", "up", 1454.2, 217.5, 12, "event")):       # (an open drop-down's arrow)
        print("button", name)
        j["buttons"][name] = {"tap": [x, y], "pts": make(P[k], around(x, y, h), P[rivals], 14, r=1)}
    # the same arrow on the Miner's drop-down and on the snowflakes' one below
    for name, x, y in (("event_panel_miner", 1246.2, 217.5), ("event_panel_flakes", 1454.2, 281.9)):
        (x0, y0), pts = j["buttons"]["event_panel"].values()
        j["buttons"][name] = {"tap": [x, y], "pts": [[round(p[0] + x - x0, 2), round(p[1] + y - y0, 2), *p[2:]] for p in pts]}
    with open(f, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(j).replace(']], "', ']],\n"').replace(']]}, "', ']]},\n"') + "\n")


if __name__ == "__main__":
    main()
