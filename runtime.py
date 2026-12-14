"""How long runs take: per-wave durations from the wave log, time from run start to each wave,
and estimates for the run in progress (when it reaches a wave, how much longer it lasts).

A wave's duration is the time between its "wave ended" row and the previous wave's row in the
same run (wave 1: from the run's start, for runs watched from the start). The median is used, so a
boon screen left open (the game pauses) or a gap in watching doesn't skew it.
"""
import datetime, statistics


_T_CACHE = {}


def _t(s):
    """'2026-12-13 19:14:25' -> timestamp. Remembered: the Runs tab rebuilds its model from every
    wave row (77,000+), and strptime on each of them every time was most of that tab's cost."""
    try:
        return _T_CACHE[s]
    except (KeyError, TypeError):
        pass
    try:
        v = datetime.datetime.strptime(s, "%Y-%m-%d %H:%M:%S").timestamp()
    except (TypeError, ValueError):
        v = None
    try:
        _T_CACHE[s] = v
    except TypeError:
        pass
    return v


class Model:
    def __init__(self, wave_rows, runs_rows, fallback=None):
        """wave_rows / runs_rows: the selected runs. fallback: a Model to borrow waves this
        selection has no (or too little) data for."""
        starts = {str(r.get("run_id")): _t(r.get("start")) for r in runs_rows
                  if str(r.get("seen_from_start")) == "1"}
        per = {}
        prev = {}
        for r in wave_rows:
            rid, t = str(r.get("run_id")), _t(r.get("time"))
            try:
                w = int(r["wave"])
            except (KeyError, ValueError, TypeError):
                continue
            if t is None:
                continue
            p = prev.get(rid)
            if p and p[0] == w - 1:
                d = t - p[1]
            elif w == 1 and starts.get(rid):
                d = t - starts[rid]
            else:
                d = None
            if d is not None and 2 <= d <= 300:
                per.setdefault(w, []).append(d)
            prev[rid] = (w, t)
        self.n = {w: len(v) for w, v in per.items()}
        self.dur = {w: statistics.median(v) for w, v in per.items() if len(v) >= 3}
        if fallback:
            for w, d in fallback.dur.items():
                self.dur.setdefault(w, d)
        # run lengths, for "how much longer will this run last"
        self.runs = []
        for r in runs_rows:
            try:
                end = int(r["end_wave"])
            except (KeyError, ValueError, TypeError):
                continue
            dur = None
            if str(r.get("seen_from_start")) == "1" and str(r.get("duration_s", "")).isdigit():
                dur = float(r["duration_s"])
            self.runs.append((end, dur))

    def wave_time(self, w):
        """Typical seconds spent on wave w (nearest known wave if w has no data)."""
        if w in self.dur:
            return self.dur[w]
        if not self.dur:
            return 20.0
        near = min(self.dur, key=lambda k: (abs(k - w), -k))
        return self.dur[near]

    def to_reach(self, w):
        """Seconds from a run's start until it reaches wave w (= finishes wave w-1)."""
        return sum(self.wave_time(k) for k in range(1, w))

    def run_length(self, end, dur):
        # a death mid-wave: count half of the wave it died on
        return dur if dur is not None else self.to_reach(end) + self.wave_time(end) / 2

    def reached(self, w):
        """Finished runs that got to wave w."""
        return [(e, d) for e, d in self.runs if e >= w]

    def expected_end(self, w):
        """(average end wave, best end wave, runs) of the runs that reached wave w, or None."""
        rs = self.reached(w)
        if not rs:
            return None
        ends = [e for e, _ in rs]
        return sum(ends) / len(ends), max(ends), len(ends)

    def remaining(self, w, in_wave):
        """Expected seconds left in a run that is on wave w and has spent in_wave s on it.
        Averaged over the runs that got this far; a run that went further counts its extra time."""
        rs = self.reached(w)
        if not rs:
            return self.wave_time(w) / 2
        base = self.to_reach(w) + in_wave
        left = [max(0.0, self.run_length(e, d) - base) for e, d in rs]
        return sum(left) / len(left)

    def eta(self, target, cur, in_wave):
        """Seconds until a run reaches wave `target`, the current run being on wave `cur` for
        in_wave s. -> (seconds, this_run): this_run False means the current run is already at or
        past it, so the estimate is for the next run (this run's expected remaining time plus the
        usual time from a run's start to that wave)."""
        if target > cur:
            return max(0.0, self.to_reach(target) - self.to_reach(cur) - in_wave), True
        return self.remaining(cur, in_wave) + self.to_reach(target), False


def fmt(s):
    """Seconds -> '3:07' or '1:02:05'."""
    s = int(round(max(0, s)))
    h, m = divmod(s, 3600)
    m, sec = divmod(m, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"
