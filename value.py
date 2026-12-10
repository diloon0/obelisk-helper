"""Demonstrated value of upgrades: how much health you had left at the end of a wave as stats improved.

Model (least squares, lightly regularised), in health points (HP):
    HP left at the end of wave w  =  wave baseline(w)  +  sum over stats of  value(stat) * steps(stat)
 * The wave baseline soaks up "later waves hit harder", so a build that only ever reached
   easy waves doesn't look better than it is.
 * steps(stat) counts upgrade purchases since the first build (STEP = one purchase).
 * The wave you died on has no end-of-wave health, so it never enters the data.

Max Health is the yardstick: +4 max health must leave you exactly +4 HP at the end of a wave
(same damage taken, 4 more HP to take it from). So
 * the "check" fit leaves Max Health free and compares its estimate with the true +4:
   how far off it lands shows how much noise is in the other numbers, and
 * the main fit pins Max Health at its true value, so the other upgrades bought alongside it
   don't get credit for (or lose credit to) it.
Several stats often change together, so this ranks upgrades roughly; it is not a true
expected value.
"""
import datetime
import numpy as np
import stats

# Stats that matter in a fight (the ones above the panel's "Resources" header) + max health.
COMBAT = ["max_health"] + stats.STATS[:stats.STATS.index("Attack Time") + 1]
LABEL = {"max_health": "Max Health"}
# One purchase of each upgrade (from the player). Stats not listed fall back to the smallest change seen.
# Max Health: the early upgrades were +4 each (later ones are +3 plus extras), so +4 it is.
STEP = {"Armor": 1, "Accuracy": 1, "Crit Chance": 1, "Lifesteal Ch.": 0.3, "Dodge": 1, "max_health": 4,
        "Health Regen": 0.2, "Attack Time": 0.03, "Attack Damage": 1, "Crit Damage": 0.05}
MIN_SIDE = 15         # wave-ends needed both before and after a stat changed to say anything
RIDGE = 0.5
BOOTS = 100


def _steps(builds):
    """-> {build_id: {stat: steps since the first build}}, {stat: step size}."""
    seq = {}
    for k in COMBAT:
        raw = [stats.number(str(b.get(k, ""))) for b in builds]
        # a one-build blip between two equal readings is a misread (e.g. max health 318, 319, 318)
        for i in range(1, len(raw) - 1):
            if raw[i - 1] is not None and raw[i - 1] == raw[i + 1] and raw[i] != raw[i - 1]:
                raw[i] = raw[i - 1]
        vals, best = [], None
        for v in raw:
            if v is not None:
                # upgrades are permanent: smooth away misreads that went the wrong way
                if best is None:
                    best = v
                else:
                    best = min(best, v) if k in stats.LOWER_IS_BETTER else max(best, v)
            vals.append(best)
        seq[k] = vals
    size = {}
    for k, vals in seq.items():
        diffs = [abs(b - a) for a, b in zip(vals, vals[1:]) if a is not None and b is not None and b != a]
        if diffs and k in STEP:
            size[k] = STEP[k]
        elif diffs:
            # smallest change, ignoring tiny ones left by a misread (e.g. max health 318 -> 319)
            med = float(np.median(diffs))
            size[k] = min(d for d in diffs if d >= 0.3 * med)
    out = {}
    for i, b in enumerate(builds):
        row = {}
        for k in size:
            v0 = next((v for v in seq[k] if v is not None), None)
            v = seq[k][i]
            row[k] = 0.0 if v is None or v0 is None else abs(v - v0) / size[k]
        out[str(b["build_id"])] = row
    return out, size


def _fit_all(X, y, nw, groups, ridge):
    """Least squares with ridge on the upgrade columns only; plus a run-level bootstrap range."""
    nf = X.shape[1] - nw
    reg = np.zeros((nf, nw + nf))
    reg[:, nw:] = np.eye(nf) * np.sqrt(ridge)

    def fit(idx):
        c, *_ = np.linalg.lstsq(np.vstack([X[idx], reg]), np.concatenate([y[idx], np.zeros(nf)]), rcond=None)
        return c[nw:]
    coef = fit(np.arange(len(y)))
    rng = np.random.default_rng(1)
    boots = []
    for _ in range(BOOTS):                 # resample whole runs: waves of one run aren't independent
        pick = rng.integers(0, len(groups), len(groups))
        boots.append(fit(np.concatenate([groups[i] for i in pick])))
    lo, hi = np.percentile(np.array(boots), [10, 90], axis=0)
    return coef, lo, hi


UNIT = {"Accuracy": "%", "Crit Chance": "%", "Dodge": "%", "Lifesteal Ch.": "%", "Attack Time": "s",
        "Health Regen": "/s", "Crit Damage": "x"}
FEW_RUNS = 3          # fewer runs than this on either side -> shown as "few runs"
FEW_WAVES = 5         # fewer waves reached by both sides -> too little to compare
FEW_RUNS_HIGHROLL = 10  # the best quarter of 5 runs is one run: luck, not a measurement


def _buys(dsteps):
    """Purchases behind a change. The panel rounds (Attack Time 1.39 -> 1.37 is one -0.03 purchase)."""
    return max(1, round(dsteps))


def _change_text(k, dsteps, size):
    sign = "-" if k in stats.LOWER_IS_BETTER else "+"
    amount = f"{sign}{round(dsteps * size, 4):g}{UNIT.get(k, '')}"
    if k == "max_health":                     # max health purchases vary in size (+4, later +3 and extras)
        return f"{LABEL.get(k, k)} {amount}"
    n = _buys(dsteps)
    return f"{LABEL.get(k, k)} {amount} ({n} purchase{'s' if n != 1 else ''})"


def purchases(builds, wave_rows, boots=200, seed=1, few_waves=FEW_WAVES, metric="wave_end", marks=None):
    """Model-free: every time your fight stats changed, compare the same waves just before and just after.

    Builds with identical fight stats are pooled into one block (pets, coin bonus etc. don't split them).
    Each block is compared with the previous block that has runs: per wave, mean HP left after minus
    before, averaged over the waves both sides reached (waves with more data on both sides count more).
    Range: resample whole runs on each side (a run's waves aren't independent), 10th-90th percentile.

    -> {"changes": [ {first_build, last_build, time, changes: [text], stats: {stat: steps},
                       max_health: +HP, value, lo, hi, runs_before, runs_after, waves, few} ... newest first ],
        "solo": [ {stat, value, lo, hi, purchases, events, few} ... ]  # per purchase, from changes where
                 # only that stat moved (a Max Health gain alongside is subtracted: it's exact) }

    metric="highroll": instead of average health, each change is scored by the health your luckiest
    quarter of runs (75th percentile) had at the end of the wave before the boss wall (the boss most runs
    die to, e.g. wave 25) - runs that died earlier count as 0. Each change also gets the share of runs
    that reached the wall (reach_before / reach_after), and the result carries "wall".

    metric="speed": how much faster the same waves were cleared, in % (= that many more kills, so coins
    from kills, per hour). Max Health can't change it, so a Max-Health-only change should show ~0%.
    Every change carries "expect": what an exact Max Health gain alone would show (its HP, or 0 for speed);
    the result carries "unit" ("HP" or "%")."""
    steps, size = _steps(builds)
    feats = list(size)
    if not feats:
        return {"changes": [], "solo": []}
    # blocks of consecutive builds with the same fight stats (a hand-marked change always starts a new one)
    marks = {str(k): v for k, v in (marks or {}).items()}
    blocks = []
    nmark = 0
    for b in builds:
        nmark += str(b["build_id"]) in marks
        sig = tuple(round(steps[str(b["build_id"])][k], 3) for k in feats) + (nmark,)
        if blocks and blocks[-1]["sig"] == sig:
            blocks[-1]["ids"].append(str(b["build_id"]))
        else:
            blocks.append({"sig": sig, "ids": [str(b["build_id"])], "time": b.get("time", "")})
    where = {bid: i for i, bl in enumerate(blocks) for bid in bl["ids"]}
    speed = metric == "speed"
    for bl in blocks:
        bl["runs"], bl["times"] = {}, {}
    for w in wave_rows:
        bid, h, wv = str(w.get("build_id") or ""), str(w.get("health") or ""), str(w.get("wave") or "")
        if bid in where and h.isdigit() and wv.isdigit():
            bl = blocks[where[bid]]
            bl["runs"].setdefault(w.get("run_id", ""), []).append((int(wv), int(h)))
            if speed:
                try:
                    t = datetime.datetime.strptime(str(w.get("time", "")), "%Y-%m-%d %H:%M:%S").timestamp()
                except ValueError:
                    continue
                bl["times"].setdefault(w.get("run_id", ""), []).append((int(wv), t))
    # A block with only a run or two is too thin to compare against: skip it, so its stat changes are
    # folded into the next solid block's (shown together, not split). The latest block always stays.
    data = [bl for bl in blocks if len(bl["runs"]) >= FEW_RUNS]
    last = next((bl for bl in reversed(blocks) if bl["runs"]), None)
    if last is not None and (not data or data[-1] is not last):
        data.append(last)
    rng = np.random.default_rng(seed)
    hr = metric == "highroll"
    if hr:
        few_waves = 0
    if speed:                                  # per run: [(wave, seconds that wave took)]
        for bl in data:
            runs = {}
            for rid, tl in bl["times"].items():
                tl = dict(sorted(tl))
                d = [(wv, tl[wv] - tl[wv - 1]) for wv in tl if wv - 1 in tl and 0 < tl[wv] - tl[wv - 1] < 120]
                if d:
                    runs[rid] = d
            bl["runs"] = runs
        data = [bl for bl in data if bl["runs"]]

    def diff_speed(ra, rb):
        """% faster: time the before-runs took over the shared waves / time the after-runs took, minus 1."""
        sa, sb = {}, {}
        for runs, s_ in ((ra, sa), (rb, sb)):
            for r in runs:
                for wv, d in r:
                    t = s_.setdefault(wv, [0, 0])
                    t[0] += d
                    t[1] += 1
        ta = tb = den = 0.0
        for wv in sa.keys() & sb.keys():
            na, nb = sa[wv][1], sb[wv][1]
            wt = na * nb / (na + nb)
            ta += wt * sa[wv][0] / na
            tb += wt * sb[wv][0] / nb
            den += wt
        return (100 * (ta / tb - 1), den) if den and tb else (None, 0)

    def top(v):                                # mean of the best quarter of runs
        v = sorted(v, reverse=True)
        k = max(1, -(-len(v) // 4))
        return sum(v[:k]) / k

    def diff_hr(ra, rb):
        if not ra or not rb:
            return None, 0
        return float(top(rb) - top(ra)), len(ra) * len(rb) / (len(ra) + len(rb))

    def diff_waves(ra, rb):
        """weighted mean over shared waves of mean(after) - mean(before)."""
        sa, sb = {}, {}
        for runs, s in ((ra, sa), (rb, sb)):
            for r in runs:
                for wv, h in r:
                    t = s.setdefault(wv, [0, 0])
                    t[0] += h
                    t[1] += 1
        num = den = 0.0
        for wv in sa.keys() & sb.keys():
            na, nb = sa[wv][1], sb[wv][1]
            wt = na * nb / (na + nb)
            num += wt * (sb[wv][0] / nb - sa[wv][0] / na)
            den += wt
        return (num / den, den) if den else (None, 0)

    diff = diff_hr if hr else diff_speed if speed else diff_waves

    out = []
    for a, b in zip(data, data[1:]):
        ra, rb = list(a["runs"].values()), list(b["runs"].values())
        wall = None
        if hr:                                 # each comparison uses the boss wall its own runs were up against
            wall = _wall(ra + rb)
            ra = [x for x in (_run_highroll(r, wall) for r in ra) if x is not None]
            rb = [x for x in (_run_highroll(r, wall) for r in rb) if x is not None]
            if min(len(ra), len(rb)) == 0:
                continue
        v, weight = diff(ra, rb)
        if v is None:
            continue
        sim = []
        for _ in range(boots):
            x, _w = diff([ra[i] for i in rng.integers(0, len(ra), len(ra))],
                         [rb[i] for i in rng.integers(0, len(rb), len(rb))])
            if x is not None:
                sim.append(x)
        sim = np.array(sim) if sim else np.array([v])
        moved = {k: b["sig"][j] - a["sig"][j] for j, k in enumerate(feats) if b["sig"][j] != a["sig"][j]}
        notes = [f"✎ {marks[i]}" for i in sorted(marks, key=int)
                 if int(a["ids"][-1]) < int(i) <= int(b["ids"][-1])]
        mh = moved.get("max_health", 0) * size.get("max_health", 0)
        shared = set() if wall else {wv for r in ra for wv, _ in r} & {wv for r in rb for wv, _ in r}
        out.append({"first_build": b["ids"][0], "last_build": b["ids"][-1], "time": b["time"],
                    "changes": notes + [_change_text(k, d, size[k]) for k, d in moved.items()], "notes": notes,
                    "stats": moved, "max_health": mh, "expect": 0.0 if speed else mh, "value": float(v),
                    "lo": float(np.percentile(sim, 10)), "hi": float(np.percentile(sim, 90)),
                    "sim": sim, "weight": weight, "runs_before": len(ra), "runs_after": len(rb),
                    "waves": len(shared),
                    "few": (min(len(ra), len(rb)) < (FEW_RUNS_HIGHROLL if hr else FEW_RUNS)
                            or len(shared) < few_waves)})
        if hr:
            out[-1]["wall"] = wall
            out[-1]["reach_before"] = sum(1 for x in ra if x > 0) / len(ra)
            out[-1]["reach_after"] = sum(1 for x in rb if x > 0) / len(rb)

    # per purchase, for stats that changed on their own (ignoring an exact Max Health gain)
    solo = {}
    for e in out:
        others = {k: d for k, d in e["stats"].items() if k != "max_health"}
        if len(others) == 1 and not e["notes"]:      # a hand-marked change rode along: not "on its own"
            (k, d), = others.items()
            if d > 0:
                n = _buys(d)
                solo.setdefault(k, []).append(((e["value"] - e["expect"]) / n,
                                               (e["sim"] - e["expect"]) / n, e["weight"], n, e["few"]))
    srows = []
    for k, ev in solo.items():
        if any(not x[4] for x in ev):
            ev = [x for x in ev if not x[4]]          # leave out thin comparisons when there are solid ones
        wts = np.array([x[2] for x in ev])
        n = min(len(x[1]) for x in ev)
        val = float(np.average([x[0] for x in ev], weights=wts))
        sims = np.average(np.array([x[1][:n] for x in ev]), axis=0, weights=wts)
        srows.append({"stat": LABEL.get(k, k), "value": val, "lo": float(np.percentile(sims, 10)),
                      "hi": float(np.percentile(sims, 90)), "purchases": sum(x[3] for x in ev),
                      "events": len(ev), "few": all(x[4] for x in ev), "step": size[k], "key": k})
    srows.sort(key=lambda d: (d["few"], -d["value"]))
    for e in out:
        del e["sim"]
    out.reverse()
    return {"changes": out, "solo": srows, "unit": "%" if speed else "HP"}


HIGHROLL_DEFAULT_WALL = 25
HIGHROLL_REACH = 0.25     # the wall is the furthest boss wave at least this share of recent runs get to


def _run_highroll(r, wall):
    """Health at the end of the wave before `wall` (0 if the run died earlier); None if the run wasn't
    watched from its start (we'd only ever see the survivors) or the needed reading is missing."""
    waves = dict(r)
    if not waves or min(waves) > 3:
        return None
    if wall - 1 in waves:
        return max(waves[wall - 1], 1)          # reached the wall
    if max(waves) < wall - 1:
        return 0                                # died before getting there
    return None


def _wall(runs):
    """The boss wave that stops most runs: the furthest multiple of 5 that HIGHROLL_REACH of runs reach."""
    runs = [dict(r) for r in runs if r and min(w for w, _ in r) <= 3]
    if not runs:
        return HIGHROLL_DEFAULT_WALL
    wall = 10
    for w in range(10, 205, 5):
        if sum(1 for r in runs if max(r) >= w - 1) / len(runs) >= HIGHROLL_REACH:
            wall = w
        else:
            break
    return wall


def estimate(builds, wave_rows, ridge=RIDGE):
    """-> {"rows": [ {stat, value (HP left per purchase), lo, hi, steps, step_size, before, after,
                      enough, fixed} ... best first ],
           "check": {expected, measured, lo, hi} or None}"""
    steps, size = _steps(builds)
    rows = [w for w in wave_rows if str(w.get("build_id", "")) in steps and str(w.get("health", "")).isdigit()]
    feats = list(size)
    if not rows or not feats:
        return {"rows": [], "check": None}
    waves = sorted({int(w["wave"]) for w in rows})
    widx = {w: i for i, w in enumerate(waves)}
    n, nw, nf = len(rows), len(waves), len(feats)
    X = np.zeros((n, nw + nf))
    y = np.zeros(n)
    for r, w in enumerate(rows):
        X[r, widx[int(w["wave"])]] = 1
        s = steps[str(w["build_id"])]
        X[r, nw:] = [s[k] for k in feats]
        y[r] = float(w["health"])
    runs = {}
    for r, w in enumerate(rows):
        runs.setdefault(w.get("run_id", r), []).append(r)
    groups = list(runs.values())

    check = None
    mh = feats.index("max_health") if "max_health" in feats else None
    if mh is not None:
        # 1) check: Max Health estimated freely, compared with the truth (+step HP per purchase)
        c, lo, hi = _fit_all(X, y, nw, groups, ridge)
        check = {"expected": float(size["max_health"]), "measured": float(c[mh]),
                 "lo": float(lo[mh]), "hi": float(hi[mh])}
        # 2) main fit: Max Health pinned at its true value
        y_main = y - X[:, nw + mh] * size["max_health"]
        keep = [j for j in range(nw + nf) if j != nw + mh]
        c2, lo2, hi2 = _fit_all(X[:, keep], y_main, nw, groups, ridge)
        others = [k for k in feats if k != "max_health"]
        res = {k: (float(c2[i]), float(lo2[i]), float(hi2[i])) for i, k in enumerate(others)}
        res["max_health"] = (float(size["max_health"]),) * 3
    else:
        c, lo, hi = _fit_all(X, y, nw, groups, ridge)
        res = {k: (float(c[i]), float(lo[i]), float(hi[i])) for i, k in enumerate(feats)}

    out = []
    for j, k in enumerate(feats):
        col = X[:, nw + j]
        before, after = int((col == 0).sum()), int((col > 0).sum())
        v, lo_, hi_ = res[k]
        out.append({"stat": LABEL.get(k, k), "value": v, "lo": lo_, "hi": hi_,
                    "steps": float(col.max()), "step_size": size[k], "before": before, "after": after,
                    "enough": min(before, after) >= MIN_SIDE, "fixed": k == "max_health"})
    out.sort(key=lambda d: (not d["enough"], -d["value"]))
    return {"rows": out, "check": check}


# ---------------------------------------------------------------- is it a good time to buy the next upgrade?
READY_MIN_RUNS = 10       # never call a change measured before this many runs (ranges from fewer
                          # runs are too optimistic: Health Regen read -11.8 ±7 at 6 runs, -0.3 at 20)
READY_HW = 8.0            # HP: half the likely range at which a change counts as measured
READY_GAIN = 0.10         # ...or when 5 more runs would narrow the range by less than this
READY_MAX_RUNS = 20       # ...or after this many runs regardless


def readiness(res, latest_build_id):
    """Has your latest stat change been measured well enough that buying the next upgrade won't waste data?
    -> {state: "ready" | "wait" | "none", text, runs, more, hw, change}"""
    ch = res.get("changes") if res else None
    if not ch:
        return {"state": "none", "text": "Upgrade timing: not enough runs recorded yet.", "runs": 0, "more": None}
    d = ch[0]
    what = "; ".join(d["changes"])
    if int(d["first_build"]) <= int(latest_build_id) <= int(d["last_build"]):
        na, nb, hw = d["runs_before"], d["runs_after"], (d["hi"] - d["lo"]) / 2
    else:                                     # just changed: no finished runs with the new stats yet
        na, nb, hw = d["runs_after"], 0, None
        what = "your newest change"

    def width(n):                             # how the range shrinks with more runs: ~ sqrt(1/na + 1/n)
        if hw is None or nb == 0:
            return None
        return hw * ((1 / na + 1 / n) / (1 / na + 1 / nb)) ** 0.5

    def ok(n):
        if n < READY_MIN_RUNS:
            return False
        if n >= READY_MAX_RUNS:
            return True
        w = width(n)
        return w is not None and (w <= READY_HW or width(n + 5) / w > 1 - READY_GAIN)

    if nb and ok(nb):
        return {"state": "ready", "runs": nb, "more": 0, "hw": hw, "change": what,
                "text": f"✓ Good time to upgrade: your last change, {what}, is measured: "
                        f"{d['value']:+.1f} HP (±{hw:.0f}) from {nb} runs."}
    if nb == 0:
        more = READY_MIN_RUNS
    else:
        more = next((k for k in range(1, READY_MAX_RUNS + 1) if ok(nb + k)), READY_MAX_RUNS - nb)
    now = f" - now ±{hw:.0f} HP from {nb} run{'s' if nb != 1 else ''}" if hw is not None else ""
    return {"state": "wait", "runs": nb, "more": more, "hw": hw, "change": what,
            "text": f"Upgrade timing: {'at least' if nb == 0 else 'about'} {more} more run{'s' if more != 1 else ''} "
                    f"to measure {what}{now}."}
