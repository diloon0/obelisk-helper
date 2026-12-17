"""Reads the enemy stats panel (opened by tapping the enemy's health bar, right of the player's).

The panel shows the enemy's name (red) and "Health cur/max" in its header, one to a few yellow
description lines ("Boss: huge health", "Hits hard, big crits"), then 9 stat rows with white
labels and right-aligned values. It belongs to the enemy closest to the player.

Rows are found by their white labels rather than at fixed heights, so a longer or shorter
description can't shift them. Values are read with the player stats panel's code (stats.py).
"""
import os, re, csv, json, time, collections
import numpy as np
import cv2
import hud, stats

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
CSV = os.path.join(DATA, "enemy_stats.csv")
PENDING = os.path.join(DATA, "enemy_stats_pending.json")

STATS = ["Attack Damage", "Armor", "Accuracy", "Dodge", "Crit Chance", "Crit Damage", "Health Regen",
         "Attack Time", "Coins Dropped"]
FORMAT = {"Attack Damage": r"\d+", "Armor": r"\d+", "Accuracy": r"\+\d+(\.\d+)?%", "Dodge": r"\d+(\.\d+)?%",
          "Crit Chance": r"\d+(\.\d+)?%", "Crit Damage": r"\d+(\.\d+)?x", "Health Regen": r"\d+(\.\d+)?/s",
          "Attack Time": r"\d+(\.\d+)?s", "Coins Dropped": r"\d+"}
ALLOWED = {n: stats._allowed(f) for n, f in FORMAT.items()}
ALLOWED_HP = set("0123456789")

ENEMY_BAR = (1370, 240)                 # tap here to open / close the panel (the enemy's health bar)
HEALTH_BOX = (1275, 228, 1471, 254)     # "Health cur/max" in the enemy's bar
OPEN_PROBE = (1285, 300, 1395, 420)     # dark with text when the panel is open
LABEL_X = (1282, 1330)                  # where the stat labels start (first word)
VALUE_X = (1395, 1480)                  # where the values sit (right-aligned)
BODY_Y = (258, 560)                     # below the health bar, down to the panel's lowest possible row

TDIR = os.path.join(HERE, "templates", "enemy_stats")   # glyph examples cut from this panel
PITCH = 23.31                           # row spacing (reference px), the same as the player's panel

# The panel shows the enemy's stats AFTER your debuffs (tested Dec 9: one level of Weary Enemies took
# the wave-15 Snow King's Attack Damage from 25 to 24). The helper can't see your debuff totals, so
# you type them in (Stats tab); each row stores them and the base values worked out from them.
DEBUFFS = ["Attack Damage", "Armor", "Crit Chance", "Crit Damage"]     # "-Enemy X" totals you can enter
DEBUFF_FIELDS = [f"Debuff {d}" for d in DEBUFFS]
BASE_FIELDS = [f"Base {d}" for d in DEBUFFS]
# (Base columns = shown + debuff were dropped on Dec 9: the panel doesn't move one-for-one with your
# totals - going from -17/-9 to -22/-11 moved the Snow King's attack by 4 and its armor not at all - so
# they'd be guesses. The shown values are what you actually fight; the totals say which setup they're for.)
FIELDS = (["first_seen", "run_id", "wave", "mode", "enemy", "is_boss", "Max Health"] + STATS
          + DEBUFF_FIELDS + ["reads_agreeing", "openings", "build_id"])


def debuff_sig(deb):
    """deb: {stat: number} -> a short text key, e.g. "1|1|0|0"."""
    return "|".join(f"{float(deb.get(d, 0)):g}" for d in DEBUFFS)


# the lowest a debuffed stat can be shown as (seen: the wave-5 Snow King's attack shows 1 with -17)
FLOOR = {"Attack Damage": 1, "Armor": 0, "Crit Chance": 0, "Crit Damage": 1.0}


def at_floor(shown, d):
    v = number(shown.get(d))
    return v is not None and v <= FLOOR[d]


def base_values(shown, deb):
    """Base stats = shown + your debuff. Where the shown value is at its floor (1 attack, 0 armor),
    the debuff may have been cut short, so the base is unknown and left blank."""
    out = {}
    for d in DEBUFFS:
        v, x = number(shown.get(d)), float(deb.get(d, 0))
        if v is None:
            out[f"Base {d}"] = ""
        elif x and at_floor(shown, d):
            out[f"Base {d}"] = ""                     # e.g. armor shown as 0: base is somewhere <= debuff
        else:
            out[f"Base {d}"] = f"{v + x:g}"
    return out


def number(s):
    m = re.search(r"-?\d+(\.\d+)?", s or "")
    return float(m.group()) if m else None


def panel_open(img, L):
    x0, y0, x1, y1 = L.box(OPEN_PROBE)
    v = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)[..., 2]
    text = float((v > 150).mean())
    return float(np.median(v)) < 90 and 0.03 < text < 0.45


class Glyphs(stats.Glyphs):
    """The stats panel's glyphs plus examples cut from this panel (its "x" and "s" come out a
    little differently, and "s" was read as "5")."""
    def __init__(self):
        super().__init__()
        if os.path.isdir(TDIR):
            for f in os.listdir(TDIR):
                if f.startswith("g_") and f.endswith(".npy"):
                    ch = {"dot": ".", "pct": "%", "slash": "/", "plus": "+"}.get(f[2:-4], f[2:-4])
                    self.sets.setdefault(ch, []).append(np.load(os.path.join(TDIR, f)))
        self.flat = {ch: np.concatenate(v) for ch, v in self.sets.items()}


def rows(img, L):
    """The 9 stat rows' centres (reference y), or None. White label lines are found first (the
    yellow description lines are left out); then the 9-row grid (fixed spacing) that the most of
    them fit is taken, so a snowflake's white core in the label column can't shift the rows."""
    found = _label_rows(img, L)
    best, hits = None, 0
    for r0 in found:
        grid = [r0 + k * PITCH for k in range(len(STATS))]
        if grid[-1] > BODY_Y[1]:
            continue
        n = sum(any(abs(g - f) <= 3 for f in found) for g in grid)
        if n > hits or (n == hits and best is not None and r0 < best[0]):
            best, hits = grid, n
    if best is None or hits < 6:
        return None
    # nothing that looks like a stat label may sit just above the first row (that would mean the
    # grid starts one row too low)
    if any(best[0] - PITCH - 3 <= f <= best[0] - PITCH + 3 for f in found):
        return None
    return best


def _label_rows(img, L):
    """Centres (reference y) of the white text lines in the panel's label column, top to bottom.
    Description lines are yellow, so they're left out."""
    x0, y0, x1, y1 = L.box((LABEL_X[0], BODY_Y[0], LABEL_X[1], BODY_Y[1]))
    hsv = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    s, v = hsv[..., 1], hsv[..., 2]
    white = ((v > 150) & (s < 60)).sum(axis=1)
    dark = (v < 70).mean(axis=1)
    rows, start = [], None
    for y in range(len(white) + 1):
        on = y < len(white) and white[y] > 1
        if on and start is None:
            start = y
        elif not on and start is not None:
            h = y - start
            if 6 * L.s <= h <= 16 * L.s:
                rows.append((y0 + (start + y) / 2 - L.y0) / L.s + 63)
            start = None
    return rows


def _read_value(img, L, G, yc, allowed, fmt, flake_check=True):
    runs = stats._row_runs(img, L, yc, VALUE_X, flake_check=flake_check)
    if not runs:
        return None, "covered"
    s, worst = "", 0.0
    for c in runs[-1]:
        ch, e = G.classify(c, allowed)
        s += ch; worst = max(worst, e)
    if worst > stats.MAX_ERR:
        return None, "unclear"
    if fmt.endswith("/s") and s.endswith("/5"):
        s = s[:-1] + "s"                    # after a "/" only "s" can follow
    if not re.fullmatch(fmt, s):
        return None, f"'{s}'"
    return s, None


def learn(samples):
    """samples: [(img, L, {stat: true value})] -> saves glyph examples to templates/enemy_stats/."""
    acc = collections.defaultdict(list)
    for img, L, truth in samples:
        ys = rows(img, L)
        for name, yc in zip(STATS, ys or []):
            if name not in truth:
                continue
            runs = stats._row_runs(img, L, yc, VALUE_X, flake_check=False)
            if not runs or len(runs[-1]) != len(truth[name]):
                print("  skip", name, truth[name]); continue
            for c, ch in zip(runs[-1], truth[name]):
                if ch in "xs":
                    acc[ch].append(c)
    os.makedirs(TDIR, exist_ok=True)
    for ch, lst in acc.items():
        np.save(os.path.join(TDIR, f"g_{ch}.npy"), np.stack(lst))
    return {ch: len(v) for ch, v in acc.items()}


def read_max_health(img, L, D):
    """The enemy's maximum health from "Health cur/max" in its bar, or None."""
    r = hud._pieces(img, L, HEALTH_BOX)
    if not r:
        return None
    ps, grey, lab = r
    ps = [p for p in ps if p["h"] >= 6 * L.s]
    if len(ps) < 4:
        return None
    med = float(np.median([p["h"] for p in ps]))
    slash = [p for p in ps if p["h"] >= 1.25 * med]
    if len(slash) != 1:
        return None
    sl = slash[0]
    right = []
    for p in [p for p in ps if p["x"] > sl["x"] + sl["w"] - 1]:
        if right and p["x"] - (right[-1]["x"] + right[-1]["w"]) > 7 * L.s:
            break
        right.append(p)
    if not right:
        return None
    m = {"grey": grey}
    mx, e = hud._classify(hud.rb._cells(m, lab, right, L.s, D), D)
    if not mx or e > hud.MAX_ERR:
        return None
    return int(mx)


def read_once(img, L, G, D, why=None):
    """-> {stat: value string} for the rows that read cleanly (plus "Max Health"), or {} if the
    panel's rows can't be laid out (not exactly 9 label lines)."""
    ys = rows(img, L)
    if ys is None:
        if why is not None:
            why["_rows"] = "unclear"
        return {}
    out = {}
    for name, yc in zip(STATS, ys):
        # Coins Dropped is yellow, which the snowflake check would take for a gold flake
        val, bad = _read_value(img, L, G, yc, ALLOWED[name], FORMAT[name], flake_check=(name != "Coins Dropped"))
        if val is not None:
            out[name] = val
        elif why is not None:
            why[name] = bad
    mh = read_max_health(img, L, D)
    if mh:
        out["Max Health"] = str(mh)
    return out


# ================================================================ what's known, what's pending
class Book:
    """Confirmed rows (enemy_stats.csv) and the tally of reads not yet confirmed.

    A (mode, wave, enemy) is confirmed once every stat has one value that was read at least
    MIN_READS times, in at least MIN_OPENINGS separate panel openings, and at least twice as
    often as any other value. Its row is written then, and it's never read again."""
    MIN_READS, MIN_OPENINGS = 3, 2
    KEYS = ["Max Health"] + STATS

    def __init__(self, write=True):
        self.write = write
        self.done = {}                       # (mode, wave, enemy, debuff sig) -> its row
        if os.path.exists(CSV):
            with open(CSV, newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            if write and rows and any(b in rows[0] for b in BASE_FIELDS):
                # one-off: rewrite without the old Base columns (kept in the backup)
                import shutil
                shutil.copy(CSV, CSV.replace(".csv", "_backup_before_drop_base.csv"))
                with open(CSV, "w", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, FIELDS, extrasaction="ignore")
                    w.writeheader()
                    w.writerows(rows)
            for r in rows:
                deb = {d: r.get(f"Debuff {d}") or 0 for d in DEBUFFS}
                self.done[(r["mode"], int(r["wave"]), r["enemy"], debuff_sig(deb))] = r
        self.pending = {}                   # "mode|wave|enemy" -> {stat: {value: [reads, [opening ids]]}}
        if os.path.exists(PENDING):
            try:
                self.pending = json.load(open(PENDING, encoding="utf-8"))
            except Exception:
                self.pending = {}

    def ref_wave(self, mode, sig, boss):
        """The lowest recorded boss wave (these debuffs) whose attack and armor are above their floors:
        re-read once a run, a change there means your debuffs changed."""
        ws = [k[1] for k, r in self.done.items() if k[0] == mode and k[2] == boss and k[3] == sig
              and not at_floor(r, "Attack Damage") and not at_floor(r, "Armor")]
        return min(ws) if ws else None

    @staticmethod
    def key(mode, wave, enemy, sig):
        return f"{mode}|{wave}|{enemy}|{sig}"

    def known(self, mode, wave, enemy, sig):
        return self.done.get((mode, wave, enemy, sig))

    def add(self, mode, wave, enemy, sig, reads, opening_id):
        """reads: [{stat: value}] from one panel opening. -> the confirmed values, or None."""
        k = self.key(mode, wave, enemy, sig)
        tally = self.pending.setdefault(k, {})
        for r in reads:
            for s, v in r.items():
                cell = tally.setdefault(s, {}).setdefault(v, [0, []])
                cell[0] += 1
                if opening_id not in cell[1]:
                    cell[1].append(opening_id)
        got, agree = {}, []
        for s in self.KEYS:
            vals = sorted(tally.get(s, {}).items(), key=lambda kv: -kv[1][0])
            if not vals:
                break
            (v, (n, ops)), rest = vals[0], vals[1:]
            if n < self.MIN_READS or len(ops) < self.MIN_OPENINGS or (rest and n < 2 * rest[0][1][0]):
                break
            got[s] = v
            agree.append(n)
        self._save_pending()
        if len(got) != len(self.KEYS):
            return None
        got["_reads_agreeing"] = min(agree)
        got["_openings"] = min(len(tally[s][got[s]][1]) for s in self.KEYS)
        return got

    def confirm(self, mode, wave, enemy, deb, values, run_id, build_id, is_boss):
        sig = debuff_sig(deb)
        self.pending.pop(self.key(mode, wave, enemy, sig), None)
        self._save_pending()
        row = {"first_seen": time.strftime("%Y-%m-%d %H:%M:%S"), "run_id": run_id, "wave": wave, "mode": mode,
               "enemy": enemy, "is_boss": int(is_boss), "reads_agreeing": values["_reads_agreeing"],
               "openings": values["_openings"], "build_id": build_id}
        row.update({s: values[s] for s in self.KEYS})
        row.update({f"Debuff {d}": f"{float(deb.get(d, 0)):g}" for d in DEBUFFS})
        self.done[(mode, wave, enemy, sig)] = row
        if self.write:
            new = not os.path.exists(CSV)
            with open(CSV, "a", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, FIELDS)
                if new:
                    w.writeheader()
                w.writerow(row)
        return row

    def _save_pending(self):
        if self.write:
            tmp = PENDING + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.pending, f)
            os.replace(tmp, PENDING)


# ================================================================ deep-wave reads (Dec 16)
# For the wave-500 planner: raw panel values at waves 200+, to test whether enemies scale faster than
# a straight line late in a run, or whether some debuffs don't apply. Separate from the book above:
# its own switch, its own file, raw values only. Every field is read from ONE frame; a read counts
# when 3 frames show the same name and identical values (enemies of one type on one wave have the
# same stats, whichever one the panel follows). The panel picture behind each read is kept.
DEEP_CSV = os.path.join(DATA, "enemy_deep.csv")
DEEP_FRAMES = os.path.join(DATA, "enemy_deep_frames.csv")     # images-only mode: every frame's read
DEEP_IMG = os.path.join(DATA, "enemy_deep_img")
DEEP_CROP = (1255, 180, 1495, 570)       # the whole panel: name, health header, descriptions, 9 rows
DEEP_KEYS = ["attack_damage", "armor", "accuracy", "dodge", "crit_chance", "crit_damage", "health_regen",
             "attack_time", "coins_dropped"]
DEEP_FIELDS = (["time", "run_id", "build_id", "wave_before", "wave_after", "wave_sure", "enemy", "is_boss",
                "max_health", "health_now"] + DEEP_KEYS + ["frames_agreeing", "image"])
FRAME_FIELDS = (["time", "run_id", "wave_before", "wave_after", "opening", "frame", "enemy",
                 "max_health", "health_now"] + DEEP_KEYS + ["problems", "image"])
CLEAR_ERR, CLEAR_MARGIN = 0.05, 1.4      # as on the resource bar: a narrow win counts as unread


def _classify2(G, c, allowed):
    """-> (best char, its error, best error of any other char)"""
    sc = sorted((float(np.abs(c - t).mean(axis=(1, 2)).min()), ch) for ch, t in G.flat.items()
                if allowed is None or ch in allowed)
    return sc[0][1], sc[0][0], (sc[1][0] if len(sc) > 1 else 9.0)


def _read_value_strict(img, L, G, yc, allowed, fmt, flake_check=True):
    # (min_word_h: a 3x5 px speck of the purple background at the panel's right edge made its own
    # word, and armor 123 was read as its "1" - Dec 16, run 1439 wave 340. Digits are ~11.5 px tall.)
    runs = stats._row_runs(img, L, yc, VALUE_X, flake_check=flake_check, min_word_h=7)
    if not runs:
        return None, "covered"
    s = ""
    for c in runs[-1]:
        ch, e, e2 = _classify2(G, c, allowed)
        if e > stats.MAX_ERR:
            return None, "unclear"
        if e > CLEAR_ERR and e2 < e * CLEAR_MARGIN:
            return None, f"close call at '{s}?'"
        s += ch
    if fmt.endswith("/s") and s.endswith("/5"):
        s = s[:-1] + "s"
    if not re.fullmatch(fmt, s):
        return None, f"'{s}'"
    return s, None


class HpDigits(hud.Digits):
    """The HUD digits plus examples cut from the enemy's red health bar (Dec 16): the red behind the
    white digits made most of them close calls against the player-bar examples alone."""
    def __init__(self):
        super().__init__()
        if os.path.isdir(TDIR):
            for f in os.listdir(TDIR):
                if f.startswith("hpdigit_") and f.endswith(".npy"):
                    d, extra = f[8:-4], np.load(os.path.join(TDIR, f))
                    self.digits[d] = np.concatenate([self.digits[d], extra]) if d in self.digits else extra


def read_health(img, L, D):
    """The enemy's "Health cur/max" -> (cur, max) or None (close calls refused). D: HpDigits."""
    r = hud._pieces(img, L, HEALTH_BOX)
    if not r:
        return None
    ps, grey, lab = r
    ps = [p for p in ps if p["h"] >= 6 * L.s]
    if len(ps) < 4:
        return None
    med = float(np.median([p["h"] for p in ps]))
    slash = [p for p in ps if p["h"] >= 1.25 * med]
    if len(slash) != 1:
        return None
    sl = slash[0]
    right = []
    for p in [p for p in ps if p["x"] > sl["x"] + sl["w"] - 1]:
        if right and p["x"] - (right[-1]["x"] + right[-1]["w"]) > 7 * L.s:
            break
        right.append(p)
    left = []
    for p in reversed([p for p in ps if p["x"] + p["w"] <= sl["x"] + 1]):
        edge = left[-1]["x"] if left else sl["x"]
        if edge - (p["x"] + p["w"]) > 7 * L.s:
            break
        left.append(p)
    left.reverse()
    if not left or not right:
        return None
    m = {"grey": grey}
    c, e1 = hud._classify(hud.rb._cells(m, lab, left, L.s, D), D, strict=True)
    mx, e2 = hud._classify(hud.rb._cells(m, lab, right, L.s, D), D, strict=True)
    if not c or not mx or max(e1, e2) > hud.MAX_ERR:
        return None
    return int(c), int(mx)


def read_deep(img, L, G, D):
    """One frame -> ({max_health, health_now, attack_damage, ...}, problems). The dict only has every
    field when every field read cleanly and passed its format check; problems lists what didn't."""
    probs, out = [], {}
    ys = rows(img, L)
    if ys is None:
        return out, ["rows"]
    for name, key, yc in zip(STATS, DEEP_KEYS, ys):
        val, bad = _read_value_strict(img, L, G, yc, ALLOWED[name], FORMAT[name],
                                      flake_check=(name != "Coins Dropped"))
        if val is None:
            probs.append(f"{key}: {bad}")
        else:
            out[key] = val
    h = read_health(img, L, D)
    if h is None:
        probs.append("health: unread")
    elif h[0] > h[1]:
        probs.append(f"health: {h[0]} > {h[1]}")
    else:
        out["health_now"], out["max_health"] = str(h[0]), str(h[1])
    return out, probs


def deep_key(name, vals):
    """What 3 frames must agree on: the name and every value except current health (it falls as the
    enemy is hit, and differs between individuals)."""
    return (name, vals["max_health"]) + tuple(vals[k] for k in DEEP_KEYS)


def crop(img, L):
    """The panel's picture (a copy, so the full frame can be let go)."""
    x0, y0, x1, y1 = L.box(DEEP_CROP)
    h, w = img.shape[:2]
    return img[max(0, y0):min(h, y1), max(0, x0):min(w, x1)].copy()


def save_crop(pic, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cv2.imwrite(path, pic)
