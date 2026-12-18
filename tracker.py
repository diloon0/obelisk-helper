"""Turns a stream of HUD readings (wave, health) into wave and run records.

 * A wave is "completed" when the wave number goes up by exactly one; we store
   the last health reading taken during that wave (health as the wave ended).
 * A run "ends" when the wave number drops (the player died and restarted at
   wave 1); the run's end wave is the wave it died on.
 * When the counter skips ahead (a boss wave or a covered wave line got too few
   reads, or you were in a menu for a bit), the skipped waves are filled in: the
   wave before gets its health, the last skipped one the health read just before
   the new wave showed, any others none, with times spread evenly in between.
 * If readings stop for a while (event hidden, game minimized), we don't guess
   what happened in between.
Records are appended to CSV files in ./data/.
"""
import os, csv, time, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
WAVES_CSV = os.path.join(DATA, "waves.csv")
RUNS_CSV = os.path.join(DATA, "runs.csv")
BUILDS_CSV = os.path.join(DATA, "builds.csv")
# Fresh start for corruption mode (after wave 100, which restarts at wave 1 with all stats at zero):
# corruption is now what runs.csv / waves.csv / builds.csv record. Everything from before (normal
# mode, and the corruption runs before its first stats read) was moved to ARCHIVE, and any normal-
# mode play from now on is added to the archive's runs.csv / waves.csv instead.
ARCHIVE = os.path.join(DATA, "archive_before_corruption")
N_WAVES_CSV = os.path.join(ARCHIVE, "waves.csv")
N_RUNS_CSV = os.path.join(ARCHIVE, "runs.csv")
OLD_C_FILES = ("runs_corruption.csv", "waves_corruption.csv")


def fresh_start_archive():
    """One-time move of the old data into ARCHIVE (nothing is deleted). -> list of files moved."""
    if not WRITE or os.path.isdir(ARCHIVE):
        return []
    os.makedirs(ARCHIVE)
    moved = []
    for name in ("runs.csv", "waves.csv", "builds.csv", "marks.csv") + OLD_C_FILES:
        src = os.path.join(DATA, name)
        if os.path.exists(src):
            os.replace(src, os.path.join(ARCHIVE, name))
            moved.append(name)
    return moved
WAVE_FIELDS = ["time", "run_id", "wave", "health", "max_health", "health_pct", "build_id", "enemy"]
RUN_FIELDS = ["start", "end", "run_id", "end_wave", "max_health", "duration_s", "seen_from_start", "build_id", "killed_by"]
GAP = 60          # seconds without readings after which we stop trusting continuity


def _ts(t):
    return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")


WRITE = True       # the app turns this off for developer test copies


def _append(path, fields, row):
    if not WRITE:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    if not new:
        with open(path, newline="", encoding="utf-8") as f:
            header = next(csv.reader(f), [])
        if header != fields:                 # older file: rewrite it with the new columns
            rows = load(path)
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
                w.writeheader()
                w.writerows(rows)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new:
            w.writeheader()
        w.writerow(row)


def load(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class RunTracker:
    def __init__(self, write=True, runs_csv=RUNS_CSV, waves_csv=WAVES_CSV):
        self.write = write
        self.runs_csv, self.waves_csv = runs_csv, waves_csv
        self.wave = None            # accepted current wave
        self.pending = None         # wave seen once, waiting for confirmation
        self.health = None          # last (cur, max) seen during the current wave
        self.max_hp = None
        self.best = None
        self.last_seen = 0.0
        self.run_id = max(self._next_run_id(runs_csv), self._last_wave_run_id(waves_csv))
        self._resume_from(waves_csv)
        self.run_start = None
        self.seen_from_start = False
        self.build_id = ""          # current stats build (set by the app)
        self.dead = False           # health hit 0; waiting for the wave counter to reset
        self.dead_wave = 0
        self.enemy_seen = {}        # enemy name -> reads during the current wave (in order seen)
        self.enemy_buf = []         # names read while a wave change is being confirmed
        self.last_enemy = None      # the enemy being fought most recently
        self.next_seen = 0          # reads of (current wave + 1) since the current wave began
        self.best_at_wave = None    # the best wave as it was when the current wave began
        self.wave_last_t = None     # last time the current wave was read (for filling in skipped waves)
        self.health_w = None        # health at that read
        self.pend_t = None          # when the pending wave was first read
        self.health_pre = None      # health just before it was

    @staticmethod
    def _next_run_id(path):
        runs = load(path)
        return (max(int(r["run_id"]) for r in runs) + 1) if runs else 1

    @staticmethod
    def _last_wave_run_id(path):
        """Highest run number in waves.csv's last rows (0 if none). Runs whose end wasn't seen have no
        runs.csv row, so after several of those runs.csv alone gives a number already used (Dec 18:
        1497-1499 all ended unseen and a restart handed out 1497 again)."""
        if not path or not os.path.exists(path):
            return 0
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - 4000))
            tail = f.read().decode("utf-8", "ignore").splitlines()[1:]
        ids = [int(p[1]) for p in (line.split(",") for line in tail)
               if len(p) > 2 and p[1].isdigit() and p[2].isdigit()]
        return max(ids, default=0)

    @staticmethod
    def _run_start_in(waves_path, run_id):
        """(start time, seen from wave 1) of run_id's first row in waves.csv, read from the end back."""
        first = None
        with open(waves_path, "rb") as f:
            size = f.seek(0, 2)
            pos, rest = size, b""
            while pos > 0:
                step = min(200000, pos)
                pos -= step
                f.seek(pos)
                chunk = f.read(step) + rest
                lines = chunk.split(b"\n")
                rest = lines[0] if pos > 0 else b""
                for line in reversed(lines[1:] if pos > 0 else lines):
                    parts = line.decode("utf-8", "ignore").split(",")
                    if len(parts) > 2 and parts[1].isdigit():
                        if int(parts[1]) == run_id:
                            first = parts
                        elif first:
                            pos = 0
                            break
        if not first:
            return (None, False)
        try:
            t = time.mktime(datetime.datetime.strptime(first[0], "%Y-%m-%d %H:%M:%S").timetuple())
        except ValueError:
            return (None, False)
        return (t, first[2] == "1")

    def _resume_from(self, waves_path):
        """waves.csv's last row may belong to a run whose end wasn't seen (the helper was closed or
        restarted). If it carries the id this tracker is about to use, the first wave read decides,
        as after losing track: higher and soon enough -> the same run continues; lower, or too long
        ago -> that run ended unseen and this is a new one (on Dec 16 the next run got that run's
        number too, and the two were mixed up)."""
        if not waves_path or not os.path.exists(waves_path):
            return
        with open(waves_path, "rb") as f:                          # only the last rows (the file is big)
            f.seek(max(0, os.path.getsize(waves_path) - 4000))
            tail = f.read().decode("utf-8", "ignore").splitlines()[1:]
        for line in reversed(tail):
            parts = line.split(",")
            if len(parts) > 2 and parts[1].isdigit() and parts[2].isdigit():
                if int(parts[1]) == self.run_id:
                    try:
                        t = time.mktime(datetime.datetime.strptime(parts[0], "%Y-%m-%d %H:%M:%S").timetuple())
                    except ValueError:
                        return
                    self.lost_wave, self.lost_t = int(parts[2]), t
                    self.lost_start = self._run_start_in(waves_path, self.run_id)
                return

    def observe(self, wave, health, t=None, enemy=None):
        """wave: (wave, best) or None; health: (cur, max) or None; enemy: name in the enemy box or None.
        Returns a list of events: ("wave_done", row) / ("run_end", row)."""
        t = t or time.time()
        events = []
        if wave is None and health is None:
            return events
        if t - self.last_seen > GAP and self.wave is not None:
            # lost track for a while: start fresh without recording anything
            self.lost_wave, self.lost_t = self.wave, self.last_seen
            self.lost_start = (self.run_start, self.seen_from_start)
            self.wave, self.pending, self.health = None, None, None
            self.enemy_seen, self.enemy_buf, self.last_enemy = {}, [], None
        self.last_seen = t
        if enemy and self.wave is not None and not self.dead:
            # a wave has several enemies (the name box shows the one being fought). Names read
            # while the wave counter doesn't (yet) confirm the current wave wait in a buffer: they
            # belong to the next wave if it turns over, otherwise to this one.
            if wave is not None and (wave[0] == self.wave or _lost_digit(wave[0], self.wave)):
                # only names read on the confirmed current wave (or its boss-fight misread, "35" as "3") can be the killer: when the death
                # is noticed late (by the wave counter resetting), the newest reads are already
                # the next run's first enemies
                self.last_enemy = enemy
                self._flush_enemies()
                self.enemy_seen[enemy] = self.enemy_seen.get(enemy, 0) + 1
            else:
                self.enemy_buf.append(enemy)
        if health is not None:
            self.max_hp = health[1]
        if wave is not None:
            self.best = wave[1]
        # Health hitting 0 *is* the death: end the run on the current wave right away and
        # ignore whatever the wave counter does until it resets to a lower wave.
        # ...but a single "0" read straight after a healthy one is a misread (a snowflake over the
        # digits: "150/515" read as "0/515" ended runs on waves 11-18 that were going fine): believe
        # a 0 when health was already low, or when it's read twice in a row
        zero = health is not None and health[0] == 0
        self.zero_n = getattr(self, "zero_n", 0) + 1 if zero else 0
        if zero and not (self.zero_n >= 2 or (self.health and self.health[0] <= 0.6 * self.health[1])):
            return events
        if zero and self.wave is not None and not self.dead:
            # a short, deadly boss fight can end before the next wave got its two reads: it
            # was still reached if it was read at all, or the best wave rose to it this run
            end = self.wave
            if self.next_seen >= 1 or (self.best == self.wave + 1 and self.best_at_wave is not None
                                       and self.best > self.best_at_wave):
                end = self.wave + 1
            elif (self.wave + 1) % 5 == 0 and self.enemy_buf.count("Snow King") >= 2:
                # the Snow King only comes on boss waves, and while it's fought it stands in front of
                # the wave line, so "55" may never get its two reads: seeing it means wave 55 was reached
                end = self.wave + 1
                self.last_enemy = self.enemy_buf[-1]
            events += self._end_run(end, t)
            self.dead = True
            self.enemy_seen, self.enemy_buf, self.last_enemy = {}, [], None
            return events
        if self.dead:
            if wave is not None and wave[0] < self.dead_wave:
                if self.pending == wave[0]:
                    self.dead = False
                    self.wave, self.health = wave[0], health
                    self.wave_last_t, self.health_w = t, health
                    self.next_seen, self.best_at_wave = 0, self.best
                    self.run_start, self.seen_from_start = t, (wave[0] == 1)
                self.pending = wave[0]
            return events
        if wave is not None:
            w, best = wave
            if self.wave is None:
                if self.pending == w:
                    # back after losing track on a higher wave: that run ended while we couldn't
                    # see it (its end wave is unknown, so no run row), and this is a new run
                    # (or on a higher one, but after far longer than those waves could take: the
                    # slowest waves run ~30 s; a short skip is left alone, since a boon screen
                    # pauses the game for as long as it's open)
                    lw = getattr(self, "lost_wave", None)
                    if lw and _lost_digit(w, lw):
                        self.pending = None      # e.g. "45" read as "4": not a new run on wave 4
                        return events
                    same = not (lw and (w < lw or (w - lw >= 3 and t - self.lost_t > 30 * (w - lw) + 60)))
                    if not same:
                        self.run_id += 1
                    self.wave, self.run_start = w, t
                    self.seen_from_start = (w == 1)
                    start = getattr(self, "lost_start", (None, False))
                    if lw and same and start[0]:
                        # the same run carries on: keep its start (Dec 16: a restart mid-run logged a
                        # 25-minute run as 378 s)
                        self.run_start, self.seen_from_start = start
                    self.lost_wave, self.lost_start = None, (None, False)
                    self.wave_last_t, self.health_w = t, health
                    self.next_seen, self.best_at_wave = 0, None   # best's history unknown after a gap
                    self.health = health
                self.pending = w
                return events
            if w == self.wave:
                self.wave_last_t, self.health_w = t, (health or self.health_w)
            if w != self.wave:
                if _lost_digit(w, self.wave):  # e.g. "30" read as "3" during the boss fight
                    return events
                if w == self.wave + 1:
                    # the next wave needs two reads, not necessarily in a row: a stray misread
                    # in between (the boss's "25" read as "55") mustn't keep resetting it
                    self.next_seen += 1
                    if self.next_seen >= 2:
                        events += self._transition(self.wave, w, t)
                        self.wave, self.health = w, health
                        self.pending = w
                        return events
                if self.pending != w:          # need two matching reads before acting
                    self.pending, self.pend_n = w, 1
                    self.pend_t, self.health_pre = t, self.health
                    return events
                self.pend_n = getattr(self, "pend_n", 1) + 1
                if w > self.wave + 1 and self.pend_n < 3:
                    # a jump of several waves is usually a misread (the wave-5 boss's "5" read as
                    # "55"): believe it only after 3 matching reads (6 until Dec 16 - but with the enemy
                    # panel up the line only shows ~0.5 s between enemies; the time check below now
                    # catches misreads)
                    return events
                if w > self.wave + 1 and self._skip_secs(w) < self.FILL_MIN_S * (w - self.wave - 1):
                    # ...and only if the waves in between had time to go by (each takes 4+ s): "223"
                    # read as "225" for a few seconds mustn't move the counter on (a later 224 then
                    # looked like a drop, which ended the run). The pending read stays, with the time
                    # it was first seen, so a misread that persists never passes this.
                    return events
                events += self._transition(self.wave, w, t)
                self.wave, self.health = w, health
                self.pending = w
                return events
            self.pending = w
        if health is not None and self.wave is not None:
            self.health = health
        return events

    def _flush_enemies(self):
        for e in self.enemy_buf:
            self.enemy_seen[e] = self.enemy_seen.get(e, 0) + 1
        self.enemy_buf = []

    def _enemy(self):
        """Every enemy read during this wave, in order, with how many reads each got:
        "Elf 4, Tree 7, Snowman 9" (a read is about every half second)."""
        return ", ".join(f"{k} {v}" for k, v in self.enemy_seen.items())

    def _row(self, wave, t, health, enemy):
        return {"time": _ts(t), "run_id": self.run_id, "wave": wave,
                "health": health[0] if health else "", "max_health": health[1] if health else "",
                "health_pct": round(100 * health[0] / health[1], 1) if health else "",
                "build_id": self.build_id, "enemy": enemy}

    MAX_FILL = 40          # fill in at most this many skipped waves...
    FILL_MIN_S = 3.0       # ...and only if at least this long went by per skipped wave (waves take 4+ s)

    def _skip_secs(self, new):
        """Seconds from the last read of the current wave to the first read of `new` (inf if unknown)."""
        a = self.wave_last_t
        if a is None or self.pend_t is None or self.pending != new or self.pend_t < a:
            return float("inf")
        return self.pend_t - a

    def _transition(self, old, new, t):
        ev = []
        rows = []
        if new == old + 1:
            rows.append(self._row(old, t, self.health, self._enemy()))
        elif new < old:
            ev += self._end_run(old, t)
            self.run_start, self.seen_from_start = t, (new == 1)
        else:
            # a jump of more than one wave: the waves in between got too few reads (a boss standing
            # in front of the wave line, the enemy panel or a menu covering it). Since Dec 16 they're
            # filled in rather than lost - a lost boss wave used to take the wave before it along.
            # Times are spread evenly from the last read of `old` to the first read of `new`
            # (observe() has already refused jumps that came quicker than waves can go by).
            a = self.wave_last_t
            b = self.pend_t if self.pend_t is not None and a is not None and self.pend_t >= a else t
            k = new - old
            if a is not None and k <= self.MAX_FILL:
                for i in range(k):
                    w = old + i
                    hp = self.health_w if i == 0 else (self.health_pre if i == k - 1 else None)
                    rows.append(self._row(w, a + (i + 1) * (b - a) / k, hp, self._enemy() if i == 0 else ""))
        for row in rows:
            if self.write:
                _append(self.waves_csv, WAVE_FIELDS, row)
            ev.append(("wave_done", row))
        self.wave_last_t, self.health_w = t, None
        self.next_seen, self.best_at_wave = 0, self.best
        self.enemy_seen = {}
        self._flush_enemies()            # the names read while the new wave was being confirmed
        return ev

    def _end_run(self, wave, t):
        row = {"start": _ts(self.run_start) if self.run_start else "", "end": _ts(t), "run_id": self.run_id,
               "end_wave": wave, "max_health": self.max_hp or "",
               "duration_s": round(t - self.run_start) if self.run_start else "",
               "seen_from_start": int(self.seen_from_start), "build_id": self.build_id,
               "killed_by": self.last_enemy or ""}
        if self.write:
            _append(self.runs_csv, RUN_FIELDS, row)
        self.run_id += 1
        self.dead_wave = wave
        return [("run_end", row)]


def _lost_digit(new, old):
    """True if `new` looks like the current or next wave with its last digit(s) missing,
    e.g. 30 read as 3 while fighting the wave-30 boss. A real new run starts at wave 1 (and a
    death is caught by health hitting 0 first), so a drop to 2+ that matches this is a misread."""
    if new >= old or new < 2:
        return False
    s = str(new)
    return any(len(str(x)) > len(s) and str(x).startswith(s) for x in (old, old + 1))


# ---------------------------------------------------------------- builds
def build_fields(stat_names):
    return ["build_id", "time", "max_health"] + list(stat_names)


def add_build(values, max_health, stat_names, t=None):
    """Store a new build (stats snapshot). -> the stored row."""
    builds = load(BUILDS_CSV)
    bid = (max(int(b["build_id"]) for b in builds) + 1) if builds else 1
    row = {"build_id": bid, "time": _ts(t or time.time()), "max_health": max_health or ""}
    row.update({k: values.get(k, "") for k in stat_names})
    _append(BUILDS_CSV, build_fields(stat_names), row)
    return {k: str(v) for k, v in row.items()}
