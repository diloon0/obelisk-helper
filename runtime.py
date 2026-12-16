"""Running totals over finished runs, for the Runs tab (rebuilt Dec 15: simple sums, no models).

Per wave number, over the selected finished runs:
  - how long a run had been going when it finished that wave (runs watched from their start)
  - each run's health % at the end of that wave, with that run's end wave
And per run: its end wave and length. Built once (at startup, or when "Show runs" changes);
each run is added with add_run() as it ends - nothing rescans the 90k+ wave rows mid-run.
"""
import collections
import datetime
import statistics


_T_CACHE = {}


def _t(s):
    """'2026-12-13 19:14:25' -> timestamp (None if it isn't one)."""
    try:
        return _T_CACHE[s]
    except (KeyError, TypeError):
        pass
    try:
        v = datetime.datetime.fromisoformat(s).timestamp()
    except (TypeError, ValueError):
        v = None
    try:
        _T_CACHE[s] = v
    except TypeError:
        pass
    return v


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


class Totals:
    def __init__(self, runs_rows, wave_rows, min_build=None):
        """runs_rows / wave_rows: everything recorded. min_build: only runs from that build on
        (None = all runs)."""
        self.min_build = min_build
        self.runs = []                                 # (end wave, length in s or None, run_id)
        self.ends = collections.Counter()              # end wave -> runs
        self.elapsed = collections.defaultdict(list)   # wave -> s since run start when it ended
        self.health = collections.defaultdict(list)    # wave -> [(health %, that run's end wave)]
        self._med = {}
        self._hp_avg = None
        by_run = collections.defaultdict(list)
        for w in wave_rows:
            by_run[str(w.get("run_id"))].append(w)
        for r in runs_rows:
            self.add_run(r, by_run.get(str(r.get("run_id")), ()))

    def keeps(self, run_row):
        if self.min_build is None:
            return True
        b = _int(run_row.get("build_id"))
        return b is not None and b >= self.min_build

    def add_run(self, r, waves):
        """A finished run (its runs.csv row) and its wave rows."""
        end = _int(r.get("end_wave"))
        if end is None or not self.keeps(r):
            return
        seen = str(r.get("seen_from_start")) == "1"
        dur = float(r["duration_s"]) if seen and str(r.get("duration_s", "")).isdigit() else None
        self._hp_avg = None
        self.runs.append((end, dur, str(r.get("run_id"))))
        self.ends[end] += 1
        start = _t(r.get("start")) if seen else None
        for w in waves:
            wv = _int(w.get("wave"))
            if wv is None:
                continue
            pct = w.get("health_pct", "")
            if pct not in ("", None, "None"):
                try:
                    self.health[wv].append((float(pct), end))
                except ValueError:
                    pass
            if start is not None:
                t = _t(w.get("time"))
                if t is not None and 0 < t - start < 6 * 3600:
                    self.elapsed[wv].append(t - start)
                    self._med.pop(wv, None)

    # ------------------------------------------------------------ per-wave numbers
    def at(self, w):
        """Usual seconds from a run's start to the end of wave w (median, so a paused boon screen
        doesn't skew it), or None with fewer than 3 runs."""
        if w not in self._med:
            v = self.elapsed.get(w)
            self._med[w] = statistics.median(v) if v and len(v) >= 3 else None
        return self._med[w]

    def to_reach(self, w):
        """Usual seconds from a run's start until it reaches wave w (= finishes wave w-1). Past the
        waves with data: the last known time plus the recent per-wave pace."""
        if w <= 1:
            return 0.0
        v = self.at(w - 1)
        if v is not None:
            return v
        known = [k for k in self.elapsed if k < w - 1 and self.at(k) is not None]
        if not known:
            return 20.0 * (w - 1)
        k = max(known)
        older = [j for j in known if j <= k - 10]
        lo = max(older) if older else None
        pace = (self.at(k) - self.at(lo)) / (k - lo) if lo else self.at(k) / k
        return self.at(k) + max(1.0, pace) * (w - 1 - k)

    def wave_time(self, w):
        return max(1.0, self.to_reach(w + 1) - self.to_reach(w))

    def health_avg(self):
        """{wave: average health %} over the selected runs (for the chart)."""
        if self._hp_avg is None:
            self._hp_avg = {w: sum(p for p, _ in v) / len(v) for w, v in self.health.items() if v}
        return self._hp_avg

    def ends_pct(self):
        n = sum(self.ends.values())
        return {w: 100 * c / n for w, c in self.ends.items()} if n else {}

    # ------------------------------------------------------------ the run in progress
    def expected_end(self, w):
        """(average end wave, best end wave, runs) of the runs that reached wave w, or None."""
        n = s = 0
        best = None
        for e, c in self.ends.items():
            if e >= w:
                n += c
                s += e * c
                best = e if best is None else max(best, e)
        return (s / n, best, n) if n else None

    def remaining(self, w, in_wave):
        """Expected seconds left in a run that is on wave w and has spent in_wave s on it."""
        base = self.to_reach(w) + in_wave
        left = [max(0.0, (d if d is not None else self.to_reach(e) + self.wave_time(e) / 2) - base)
                for e, d, _ in self.runs if e >= w]
        return sum(left) / len(left) if left else self.wave_time(w) / 2

    def eta(self, target, cur, in_wave):
        """Seconds until a run reaches wave `target` (the current run being on `cur` for in_wave s).
        -> (seconds, this_run): this_run False = it's for the next run."""
        if target > cur:
            return max(0.0, self.to_reach(target) - self.to_reach(cur) - in_wave), True
        return self.remaining(cur, in_wave) + self.to_reach(target), False


def fmt(s):
    """Seconds -> '3:07' or '1:02:05'."""
    s = int(round(max(0, s)))
    h, m = divmod(s, 3600)
    m, sec = divmod(m, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"
