"""Snowflake upgrade planner for the Idle Obelisk Miner winter event.

Game numbers (upgrade costs, the snowflake income formula) come from the
community "Snowflake Upgrade Planner" by danik2212:
https://danik2212.github.io/ObeliskMinerIdleEventOptimizer/
This is an independent Python implementation of the same idea: find the buying
order that maxes all snowflake upgrades in the least total time.
"""
import numpy as np

NAMES = ["Auto Catch", "Snowfall Rate", "Golden Snowflakes", "Golden Multiplier",
         "Rainbow Snowflakes", "Rainbow Multiplier", "Bonus Snowfall"]
LONG_NAMES = ["+4% Snowflake Auto Catch", "+5% Snowfall Rate", "+2% Golden Snowflakes",
              "+1x Golden Snowflake Multiplier", "+1% Rainbow Snowflakes",
              "+1x Rainbow Snowflake Multiplier", "0.5% Chance Per Catch (Bonus Snowfall)"]
NORMAL_COSTS = [
    [10, 14, 20, 28, 39, 55, 77, 108, 151, 211, 295, 413, 578, 809, 1133, 1586, 2220, 3108, 4351, 6091,
     8527, 11938, 16713, 23398, 32757],
    [10, 13, 16, 20, 25, 31, 39, 49, 61, 76, 95, 119, 149, 186, 233, 291, 364, 455, 569, 711],
    [100, 140, 196, 274, 384, 538, 753, 1054, 1476, 2066, 2892, 4049, 5669, 7937, 11112],
    [250, 350, 490, 686, 960, 1344, 1882, 2635, 3689, 5165],
    [500, 700, 980, 1372, 1921, 2689, 3765, 5271, 7379, 10331],
    [1000, 1400, 1960, 2744, 3842, 5379, 7531, 10543, 14760, 20664, 28930, 40502, 56703, 79384, 111138],
    [2500],
]

# Corruption mode (after wave 100) has its own snowflake upgrades: higher caps (25/20/25/20/20/20/1)
# and prices that grow without the normal table's step-by-step rounding. Checked against the game:
# Auto Catch 10 costs 207 (= 10 x 1.4^9), Snowfall Rate 8 costs 40 (~1.22x a level); the other
# tracks' first prices match normal mode and are assumed to grow 1.4x a level like there.
CORRUPT_CAPS = [25, 20, 25, 20, 20, 20, 1]
CORRUPT_GROWTH = [1.4, 1.22, 1.4, 1.4, 1.4, 1.4, 1.0]
CORRUPT_COSTS = [[int(round(NORMAL_COSTS[t][0] * CORRUPT_GROWTH[t] ** n)) for n in range(CORRUPT_CAPS[t])]
                 for t in range(7)]

MODE = "corruption"
COSTS = CORRUPT_COSTS if MODE == "corruption" else NORMAL_COSTS
CAPS = [len(c) for c in COSTS]


def income(lv, manual):
    """Snowflakes per hour. lv: 7 levels (ints or numpy arrays); manual: share of the
    remaining flakes caught by hand / by the helper (0..1)."""
    auto = lv[0] * 0.04
    catch = auto + (1 - auto) * manual
    gold = lv[2] * 0.02
    rainbow = lv[4] * 0.01
    reward = 1 - gold + gold * (5 + lv[3]) * (1 + rainbow * (4 + lv[5]))
    bonus = 1 + lv[6] * 0.005 * 10 * catch          # bonus flakes can't trigger another burst
    return 225 * (1 + 0.05 * lv[1]) * catch * reward * bonus


def next_cost(levels, track):
    return COSTS[track][levels[track]] if levels[track] < CAPS[track] else None


def _unlocked(lv, t):
    """Golden Multiplier, Rainbow Snowflakes and Rainbow Multiplier each need 1 level in the one above."""
    return t not in (3, 4, 5) or lv[t - 1] >= 1


def solve_greedy(start, manual, max_rows=20):
    """Fast buying order for big upgrade lists (corruption mode: the exact search below would have
    hundreds of millions of states). Each step buys whatever adds the most snowflakes per hour per
    snowflake spent, looking two purchases ahead (so an upgrade that only pays off once the next one
    unlocks, like Golden Snowflakes before its Multiplier, still gets bought)."""
    lv = [int(x) for x in start]
    rows, hours = [], 0.0
    while len(rows) < max_rows:
        base = income(lv, manual)
        best = None
        for t in range(7):
            if lv[t] >= CAPS[t] or not _unlocked(lv, t):
                continue
            c1 = COSTS[t][lv[t]]
            l1 = list(lv); l1[t] += 1
            gain = income(l1, manual) - base
            cands = [(gain / c1, (t,))]
            for u in range(7):
                if l1[u] >= CAPS[u] or not _unlocked(l1, u):
                    continue
                l2 = list(l1); l2[u] += 1
                cands.append(((income(l2, manual) - base) / (c1 + COSTS[u][l1[u]]), (t, u)))
            score, seq = max(cands)
            if best is None or score > best[0]:
                best = (score, seq)
        if best is None:
            break
        t = best[1][0]                         # buy the first step, then look again
        cost = COSTS[t][lv[t]]
        hours += cost / income(lv, manual) if income(lv, manual) > 0 else 0.0
        lv[t] += 1
        rows.append({"track": t, "level": lv[t], "cost": cost, "rate": income(lv, manual), "hours": hours})
    return float(income([int(x) for x in start], manual)), rows


def solve(start, manual, max_rows=20):
    """-> (current rate, [ {track, level, cost, rate, hours} ... ]) - the time-optimal buying order."""
    start = [int(x) for x in start]
    if int(np.prod([CAPS[i] - start[i] + 1 for i in range(7)])) > 40_000_000:
        return solve_greedy(start, manual, max_rows)
    if start[0] == 0 and manual == 0:
        return 0.0, [{"track": 0, "level": 1, "cost": COSTS[0][0], "rate": income([1] + start[1:], manual),
                      "hours": None}]
    widths = [CAPS[i] - start[i] + 1 for i in range(7)]
    shape = tuple(widths)
    n = int(np.prod(widths))
    strides = [int(np.prod(widths[i + 1:])) for i in range(7)]      # C order
    # total number of purchases made, per state; states are processed from "everything bought" backwards
    total = np.zeros(shape, np.uint8)
    for i in range(7):
        sh = [1] * 7; sh[i] = widths[i]
        total += np.arange(widths[i], dtype=np.uint8).reshape(sh)
    total = total.ravel()
    dp = np.zeros(n, np.float64)              # hours to max everything from this state
    choice = np.zeros(n, np.uint8)
    costs = [np.array(c + [0], np.float64) for c in COSTS]
    top = int(sum(w - 1 for w in widths))
    for s in range(top - 1, -1, -1):
        idx = np.flatnonzero(total == s)
        offs = np.unravel_index(idx, shape)
        lv = [start[i] + offs[i] for i in range(7)]
        rate = income(lv, manual)
        best = np.full(idx.size, np.inf)
        pick = np.zeros(idx.size, np.uint8)
        for t in range(7):
            ok = offs[t] < widths[t] - 1
            if not ok.any():
                continue
            nb = np.where(ok, idx + strides[t], idx)
            cand = np.where(ok, costs[t][lv[t]] / rate + dp[nb], np.inf)
            better = cand < best                 # strict: earliest track wins ties
            best = np.where(better, cand, best)
            pick = np.where(better, t, pick)
        dp[idx] = best
        choice[idx] = pick
    rows, lv, hours, i = [], list(start), 0.0, 0
    while i != n - 1 and len(rows) < max_rows:
        t = int(choice[i])
        cost = COSTS[t][lv[t]]
        hours += cost / income(lv, manual)
        lv[t] += 1
        rows.append({"track": t, "level": lv[t], "cost": cost, "rate": income(lv, manual), "hours": hours})
        i += strides[t]
    return float(income(start, manual)), rows
