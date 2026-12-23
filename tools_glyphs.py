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
            "floors": {"Gemini": 60}}      # which star was beside which floor when the pictures were taken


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


def samples(folder, want=None):
    ims, out, bad = {}, [], []
    for n, (pic, box, t) in enumerate(fields()):
        if want and not want(n):
            continue
        if pic not in ims:
            im = cv2.imread(os.path.join(folder, pic + ".png"))
            ims[pic] = im, ec.Layout(ec._find_mauve(im))
        c = readers.cells(*ims[pic], box)
        if len(c) != len(t):
            bad.append((pic, t, len(c)))
            continue
        out += list(zip(t, c))
    return out, bad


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
    np.savez_compressed(readers.STAR_TILES, **stars)
    S, bad = samples(ARGS[0])
    a, c = atlas(S)
    # two different characters that look alike mean a wrong known value: say so instead of learning it
    d = np.abs(c[:, None].astype(int) - c[None]).mean((2, 3)) / 255 + (a[:, None] == a[None])
    i, j = np.unravel_index(d.argmin(), d.shape)
    print(f"closest two different characters: {a[i]} and {a[j]}, {d.min():.3f} apart")
    if d.min() < 0.08:
        sys.exit("A known value in tests/readings.json must be wrong - nothing saved.")
    np.savez_compressed(readers.ATLAS, chars=a, cells=c)
    print(len(S), "characters ->", len(a), "patterns:", "".join(sorted(set(a))), "| wrong character count:", bad)
