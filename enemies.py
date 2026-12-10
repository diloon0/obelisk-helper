"""Reads which enemy you're fighting from the name box next to yours ("Snowman", "Tree"...).

The name's colour changes (orange / red / magenta), so only the letter shapes are used: the
coloured, non-blue pixels (drifting snowflakes are cyan), cropped tight and scaled back to the
reference layout, are compared with the known names in templates/enemies/<Name>.npz.
A shape that matches nothing is saved once in templates/enemies/new/ (with a picture) so it can
be labelled later, and reads as None meanwhile.
"""
import os
import numpy as np
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
TDIR = os.path.join(HERE, "templates", "enemies")
NAME_BOX = (1278, 203, 1440, 230)     # enemy's name, left of the dropdown arrow (reference layout)
H = 12                                # signature height (reference px)
MATCH = 0.80                          # overlap needed to call two names the same
BOSSES = {"Snow King"}


def signature(img, L):
    """-> (mask HxW 0/1, picture) of the name text, or None if no clean name is shown."""
    x0, y0, x1, y1 = L.box(NAME_BOX)
    reg = img[max(0, y0):y1, max(0, x0):x1]
    if reg.size == 0:
        return None
    hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)
    h, sat = hsv[..., 0], hsv[..., 1]
    # drifting snowflakes are pale cyan (saturation ~100-150) - leave those out; the "Snowflake"
    # enemy's name is a fully saturated teal (hue ~90, saturation 240+), so keep that
    blue = (h >= 80) & (h <= 130) & ~((h <= 97) & (sat > 200))
    m = (sat > 90) & (hsv[..., 2] > 110) & ~blue
    if m.sum() < 25 * L.s * L.s:
        return None                                   # no name shown
    ys, xs = np.nonzero(m)
    hh, ww = (ys.max() - ys.min() + 1) / L.s, (xs.max() - xs.min() + 1) / L.s
    if not (8 <= hh <= 15 and 15 <= ww <= 110):
        return None
    crop = m[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.uint8)
    w = max(1, int(round(ww)))
    crop = cv2.resize(crop * 255, (w, H), interpolation=cv2.INTER_AREA) > 100
    return crop.astype(np.uint8), reg[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def _overlap(a, b):
    if abs(a.shape[1] - b.shape[1]) > 3:
        return 0.0
    w = min(a.shape[1], b.shape[1])
    best = 0.0
    for da in range(a.shape[1] - w + 1):
        for db in range(b.shape[1] - w + 1):
            x, y = a[:, da:da + w], b[:, db:db + w]
            u = (x | y).sum()
            best = max(best, (x & y).sum() / u if u else 0.0)
    return best


class Enemies:
    def __init__(self, save_new=True):
        self.save_new = save_new
        self.known, self.new = [], []
        if os.path.isdir(TDIR):
            for fn in sorted(os.listdir(TDIR)):
                if fn.endswith(".npz"):
                    self.known.append((fn[:-4], np.load(os.path.join(TDIR, fn))["mask"]))
        nd = os.path.join(TDIR, "new")
        if os.path.isdir(nd):
            self.new = [np.load(os.path.join(nd, f))["mask"] for f in os.listdir(nd) if f.endswith(".npz")]

    def identify(self, img, L):
        """-> enemy name, or None if no known name is readable."""
        s = signature(img, L)
        if s is None:
            return None
        mask, pic = s
        best, name = 0.0, None
        for n, m in self.known:
            o = _overlap(mask, m)
            if o > best:
                best, name = o, n
        if best >= MATCH:
            return name
        if self.save_new and len(self.new) < 30 and not any(_overlap(mask, m) >= MATCH for m in self.new):
            nd = os.path.join(TDIR, "new")
            os.makedirs(nd, exist_ok=True)
            k = len(self.new) + 1
            np.savez(os.path.join(nd, f"new_{k:02d}.npz"), mask=mask)
            cv2.imwrite(os.path.join(nd, f"new_{k:02d}.png"),
                        cv2.resize(pic, None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST))
            self.new.append(mask)
        return None


# ---------------------------------------------------------------- analysis
def parse(cell):
    """'Elf 4, Mimic 2' -> {'Elf': 4, 'Mimic': 2}"""
    out = {}
    for part in (cell or "").split(","):
        part = part.strip()
        if part:
            name, _, n = part.rpartition(" ")
            out[name] = int(n) if n.isdigit() else 1
    return out


def summarize(wave_rows, runs_rows, min_wave=1, max_wave=999):
    """Per enemy: in how many (non-boss) waves it showed up, and how much more health those waves
    cost than waves of the same number without it. Health lost on a wave = health when the
    previous wave ended - health when this one ended (so regen during the wave is counted in).
    -> (rows sorted by extra damage, number of waves with enemy data)"""
    prev, waves = {}, []
    for r in wave_rows:
        try:
            run, w, hp = r["run_id"], int(r["wave"]), int(r["health"])
        except (KeyError, ValueError, TypeError):
            continue
        p = prev.get(run)
        prev[run] = (w, hp)
        en = parse(r.get("enemy"))
        if not en or not p or p[0] != w - 1 or not (min_wave <= w <= max_wave) or any(e in BOSSES for e in en):
            continue
        waves.append((w, set(en), p[1] - hp))
    names = sorted({e for _, en, _ in waves for e in en})
    out = []
    for name in names:
        by_w = {}
        for w, en, lost in waves:
            by_w.setdefault(w, ([], []))[0 if name in en else 1].append(lost)
        num = den = 0.0
        for w, (yes, no) in by_w.items():
            if yes and no:
                k = min(len(yes), len(no))
                num += k * (sum(yes) / len(yes) - sum(no) / len(no))
                den += k
        seen = sum(name in en for _, en, _ in waves)
        lost = [l for _, en, l in waves if name in en]
        out.append({"enemy": name, "waves": seen, "share": seen / len(waves) if waves else 0,
                    "avg_lost": sum(lost) / len(lost) if lost else None,
                    "extra": num / den if den else None, "pairs": int(den),
                    "deaths": sum(1 for r in runs_rows if r.get("killed_by") == name
                                  and min_wave <= int(r.get("end_wave") or 0) <= max_wave)})
    out.sort(key=lambda d: -(d["extra"] if d["extra"] is not None else -1e9))
    return out, len(waves)
