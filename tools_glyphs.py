"""Makes readers_glyphs.npz (the character patterns for readers.py) from saved pictures whose values are
known. Developer tool: python tools_glyphs.py <picture folder>. The known values are in tests/readings.json."""
import json, os, sys
import numpy as np
import cv2
sys.argv, ARGS = [sys.argv[0], "--no-lock"], sys.argv[1:]
import event_collector as ec      # noqa: E402
import readers      # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
STARS_IN = {"floors_w1": {"Libra": 4, "Sagittarius": 7, "Leo": 13, "Scorpio": 21, "Aries": 26, "Taurus": 36, "Virgo": 41},
            "floors": {"Gemini": 60}, "floors_w1@cancer": {"Cancer": 4, "Aquarius": 34},
            "floors@capricorn": {"Capricorn": 57}}      # which star was beside which floor when the pictures were taken


def fields():
    """-> [(picture, box, expected text)]"""
    d = json.load(open(os.path.join(HERE, "tests", "readings.json"), encoding="utf-8"))
    out = []
    for pic, f in d.items():
        for k, v in f.items():
            if k in ("ore", "bar", "bag"):
                out += [(pic, readers.row_box(i, k), t) for i, t in enumerate(v) if t]
            elif k == "at":                       # one-off places: [x0, y0, x1, y1, text] on the 42 % picture
                out += [(pic, readers._box(*a[:4]), a[4]) for a in v]
            else:
                out.append((pic, readers.FIELDS[k], v))
    return out


SIZES = (1.0, 0.677, 0.6, 0.8)     # as taken (4K), and as the game looks on a smaller screen (0.677: over Parsec)


def samples(folder, want=None, sizes=SIZES):
    out, bad = [], []
    for z in sizes:
        o, b = _samples(folder, want, z)
        out += o
        bad += b
    return out, bad


def _samples(folder, want, size):
    ims, out, bad = {}, [], []
    for n, (pic, box, t) in enumerate(fields()):
        if want and not want(n):
            continue
        if pic not in ims:
            im = cv2.imread(os.path.join(folder, pic + ".png"))
            x, y, s = ec._find_mauve(im)
            if size != 1:
                im = cv2.resize(im, None, fx=size, fy=size, interpolation=cv2.INTER_AREA)
            ims[pic] = im, ec.Layout((x * size, y * size, s * size))
        c = readers.cells(*ims[pic], box)
        if len(c) != len(t):
            bad.append((pic, t, len(c)))
            continue
        out += list(zip(t, c))
    return out, bad


def small():
    """The 0 of "02h" in the Cloud menu of a 1540 px high window (Augury, Dec 31: it was unclear, so nothing was saved).
    tests/play_times_1540.png is a picture of it with only the two play times left. Only that one is learned: the other digits
    were clear, and with all of them learned a "200" and a "4.995m" elsewhere no longer were. -> [(digit, cell)]"""
    im = cv2.imread(os.path.join(HERE, "tests", "play_times_1540.png"))
    return [("0", readers.cells(im, ec.Layout(ec._find_mauve(im)), readers.PLAYED["cloud"])[3])]


def atlas(S, near=0.035):
    """Keeps an example only if no kept one of the same character is already this close."""
    chars, cells = [], []
    for ch, c in S:
        if not any(k == ch and np.abs(o.astype(int) - c).mean() / 255 < near for k, o in zip(chars, cells)):
            chars.append(ch); cells.append(c)
    return np.array(chars), np.array(cells)


if __name__ == "__main__":
    stars = {}
    for pic, f in STARS_IN.items():
        im = cv2.imread(os.path.join(ARGS[0], pic + ".png"))
        stars.update({n: readers.star_tile(im, ec.Layout(ec._find_mauve(im)), k) for n, k in f.items()})
    im = cv2.imread(os.path.join(ARGS[0], "floors_w1@cancer39.png"))       # squares hidden under the "please update" notice
    stars.update({f"_{f}": readers.star_tile(im, ec.Layout(ec._find_mauve(im)), f) for f in (25, 27)})
    np.savez_compressed(readers.STAR_TILES, **stars)
    a, c = atlas(samples(ARGS[0], sizes=(1.0,))[0])
    # two different characters that look alike mean a wrong known value: say so instead of learning it
    d = np.abs(c[:, None].astype(int) - c[None]).mean((2, 3)) / 255 + (a[:, None] == a[None])
    i, j = np.unravel_index(d.argmin(), d.shape)
    print(f"closest two different characters: {a[i]} and {a[j]}, {d.min():.3f} apart")
    if d.min() < 0.08:
        sys.exit("A known value in tests/readings.json must be wrong - nothing saved.")
    modes = {}
    for k in readers.DRONES[1:]:
        im = cv2.imread(os.path.join(ARGS[0], f"home@drones_{k}.png"))
        modes[k] = readers.drone_label(im, ec.Layout(ec._find_mauve(im)))
    np.savez_compressed(readers.DRONE_FILE, **modes)
    S, bad = samples(ARGS[0])
    a, c = atlas(S + small())
    np.savez_compressed(readers.ATLAS, chars=a, cells=c)
    print(len(S), "characters ->", len(a), "patterns:", "".join(sorted(set(a))), "| wrong character count:", bad)
