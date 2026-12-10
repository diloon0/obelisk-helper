"""Event pets ("Event Buddies") shown left of the playfield with "Lv N" under each.

Each pet adds a fixed bonus per level (from the game's Event Buddies screen):
  Jingle Bug  - +5% Coin Income per level            (levels up on monster kills)
  Coal Sprite - +0.5% Golden Resource Chance per level (levels up on ore nodes mined)
"""
import numpy as np
import cv2
import stats

PETS = [
    {"name": "Jingle Bug", "bonus": "Coin Income", "per_level": 5.0, "max": 20},
    {"name": "Coal Sprite", "bonus": "Golden Resource Chance", "per_level": 0.5, "max": 20},
]
STRIP = (1005, 420, 1062, 800)          # reference-layout column left of the playfield


def bonus_text(pet, level):
    v = pet["per_level"] * level
    return f"+{v:g}% {pet['bonus']}"


def _text_lines(img, L):
    """Vertical centres (reference units) of the text lines in the pet strip."""
    x0, y0, x1, y1 = L.box(STRIP)
    reg = img[y0:y1, x0:x1]
    hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)
    m = (hsv[..., 2] > 150) & (hsv[..., 1] < 60)
    rows = m.sum(axis=1)
    lines, start = [], None
    for y, c in enumerate(list(rows) + [0]):
        if c > 2 and start is None:
            start = y
        elif c <= 2 and start is not None:
            h = y - start
            if 7 * L.s <= h <= 16 * L.s:            # a line of text, not a sprite
                lines.append((y0 + (start + y) / 2 - L.y0) / L.s + 63)
            start = None
    return lines


def read_levels(img, L, G):
    """-> [Jingle Bug level, Coal Sprite level] or None (both must read cleanly)."""
    lines = _text_lines(img, L)
    levels = []
    for yc in lines:
        runs = stats._row_runs(img, L, yc, (STRIP[0], STRIP[2]), flake_check=True, adaptive=True)
        if not runs:
            continue
        cells = runs[-1]                           # "Lv 12": the number is the last word
        s, worst = "", 0.0
        for c in cells:
            if c.sum() < 0.15 * c.size:            # a speck (e.g. off the playfield edge), not a digit
                continue
            ch, e = min(((d, float(np.abs(c - t).mean(axis=(1, 2)).min())) for d, t in G.flat.items()
                         if d.isdigit()), key=lambda z: z[1])
            s += ch; worst = max(worst, e)
        if s and worst <= stats.MAX_ERR:
            levels.append(int(s))
    if len(levels) != len(PETS):
        return None
    if any(not 0 <= lv <= p["max"] for lv, p in zip(levels, PETS)):
        return None
    return levels


# ================================================================ Event Buddies panels (Snowflakes tab)
# Since the Dec 9 update the pets walk along the playfield path, so their "Lv N" labels move about.
# The bottom of the Snowflakes tab has an "Event Buddies" panel per pet (Jingle Bug first, then Coal
# Sprite) whose header ends in "Lv N/20": that's where the levels are read now.
PANEL_X = (1380, 1495)                  # reference-layout x range of the "Lv N/20" header text
PANEL_Y = (240, 930)                    # visible part of the list (above the bottom tab bar)
_LV_RE = None


def read_panel_levels(img, L, G):
    """-> [Jingle Bug level, Coal Sprite level] from the Event Buddies panels, or None unless
    exactly one "N/20" header is found per pet."""
    import re
    found = []                          # (y, text) of each "N/max" line, top to bottom
    yc = PANEL_Y[0]
    while yc < PANEL_Y[1]:
        runs = stats._row_runs(img, L, yc, PANEL_X, flake_check=False)
        hit = None
        if runs:
            s, worst = "", 0.0
            for c in runs[-1]:
                ch, e = G.classify(c, set("0123456789/"))
                s += ch; worst = max(worst, e)
            if worst <= stats.MAX_ERR and re.fullmatch(r"\d{1,2}/\d{2}", s):
                hit = s
        if hit:
            if found and yc - found[-1][0] < 20:
                found[-1][2].append(hit)    # the same line, seen from a slightly different height
            else:
                found.append([yc, None, [hit]])
        yc += 2
    if len(found) != len(PETS):
        return None
    out = []
    for (_, _, hits), p in zip(found, PETS):
        best = max(set(hits), key=hits.count)
        lv, mx = (int(x) for x in best.split("/"))
        if mx != p["max"] or not 0 <= lv <= mx:
            return None
        out.append(lv)
    return out
