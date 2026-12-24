"""Watching the work-hours lock (the home desktop; settings key "work_lock", switched on by
setup_desktop.ps1 - there's deliberately no tick box for it).

The lock itself is a Windows scheduled task, "Obelisk work-hours lock", that runs
C:\\ProgramData\\ObeliskLock\\parsec_lock.ps1 as SYSTEM every 2 minutes: on weekdays from 8:00 to 16:00 it
switches Parsec off, the rest of the time back on. Each run writes the time to status.txt.

The only thing this module does to Parsec is reopen its app after a work block (see reopen_parsec):
the lock switches the Parsec service back on at 16:00, but the Parsec app the laptop connects to
doesn't come back by itself (Dec 22: Augury couldn't connect at 16:03 until the app was started).

Every 2 minutes it checks two things:
  - status.txt was written in the last 15 minutes (else the task has been switched off or deleted);
  - during work hours, no Parsec program has been running for 3 checks in a row (the task would have
    closed it within 2 minutes).
If either fails, the lock has been got around, and the Store's freebies are paused until the end of the
next work block (16:00 on the next weekday). The pause is kept in data/worklock.json, so restarting the
helper doesn't lift it, and fixing the lock doesn't either - that's the point.

Days off (holidays, vacation; days_off.py) are in days_off.txt, which only the lock itself writes. They
count like a weekend here too.
"""
import datetime, json, os, subprocess, threading, time

LOCK_DIR = r"C:\ProgramData\ObeliskLock"
STATUS = os.path.join(LOCK_DIR, "status.txt")
START_H, END_H = 8, 16           # work hours, weekdays
CHECK_S = 120                    # how often the helper looks
STALE_S = 15 * 60                # status.txt older than this: the task isn't running
PARSEC_STRIKES = 3               # checks in a row with Parsec running in work hours
PARSEC_EXES = ("parsecd.exe", "pservice.exe")


DAYS_OFF = os.path.join(LOCK_DIR, "days_off.txt")


def days_off():
    """The accepted days off, as a set of "2026-12-31" texts (empty if there's no list)."""
    try:
        with open(DAYS_OFF, encoding="ascii", errors="ignore") as f:
            return {line.strip() for line in f if line.strip()}
    except OSError:
        return set()


def workday(day):
    return day.weekday() < 5 and day.isoformat() not in days_off()


def in_hours(t):
    d = datetime.datetime.fromtimestamp(t)
    return workday(d.date()) and START_H <= d.hour < END_H


def penalty_end(t):
    """16:00 on the first workday whose 16:00 is still ahead of t."""
    d = datetime.datetime.fromtimestamp(t)
    day = d.date()
    while True:
        end = datetime.datetime.combine(day, datetime.time(END_H))
        if workday(day) and end > d:
            return end.timestamp()
        day += datetime.timedelta(days=1)


def parsec_running():
    """True if a Parsec program is running (any user, SYSTEM included)."""
    out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True,
                         creationflags=subprocess.CREATE_NO_WINDOW, timeout=20).stdout.lower()
    return any(f'"{exe}"' in out for exe in PARSEC_EXES)


PARSEC_APP = r"C:\Program Files\Parsec\parsecd.exe"
REOPEN_MIN = 20                  # after a work block ends, reopen the Parsec app for this many minutes


def tasks():
    return subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True,
                          creationflags=subprocess.CREATE_NO_WINDOW, timeout=20).stdout.lower()


def service_running():
    out = subprocess.run(["sc", "query", "Parsec"], capture_output=True, text=True,
                         creationflags=subprocess.CREATE_NO_WINDOW, timeout=20).stdout
    return "RUNNING" in out


def reopen_parsec(now, log=None):
    """Just after a weekday work block ends (16:00-16:20): if the Parsec service is back on but its app
    isn't running, start the app, so the laptop can connect again. Never during work hours, never
    later in the evening (if you close Parsec on purpose, it stays closed). -> True if started."""
    d = datetime.datetime.fromtimestamp(now)
    if in_hours(now) or not workday(d.date()) or not (d.hour == END_H and d.minute < REOPEN_MIN):
        return False
    if not os.path.exists(PARSEC_APP) or '"parsecd.exe"' in tasks() or not service_running():
        return False
    subprocess.Popen([PARSEC_APP], creationflags=subprocess.DETACHED_PROCESS, close_fds=True)
    if log:
        log("Work-hours lock: work hours are over - reopened the Parsec app so the laptop can connect.")
    return True


def status_age(now, path=STATUS):
    try:
        return now - os.path.getmtime(path)
    except OSError:
        return None


def when(t):
    return datetime.datetime.fromtimestamp(t).strftime("%a %#I:%M %p")


class Watch:
    def __init__(self, state_path, write=True, status=STATUS, procs=parsec_running, started=None):
        self.state_path, self.write, self.status, self.procs = state_path, write, status, procs
        self.started = time.time() if started is None else started
        self.until, self.why, self.seen_lock = 0.0, "", False
        self.strikes, self.last_check = 0, 0.0
        try:
            with open(state_path, encoding="utf-8") as f:
                st = json.load(f)
            self.until, self.why = float(st.get("until", 0)), st.get("why", "")
            self.seen_lock = bool(st.get("seen_lock", False))
        except (OSError, ValueError):
            pass

    def _save(self):
        if not self.write:
            return
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        with open(self.state_path, "w", encoding="utf-8") as f:
            json.dump({"until": self.until, "why": self.why, "seen_lock": self.seen_lock}, f)

    def paused(self, now):
        return now < self.until

    def check(self, now):
        """-> (log line, also notify?) or None. Call often; it only looks every CHECK_S."""
        if now - self.last_check < CHECK_S:
            return None
        self.last_check = now
        if self.until and now >= self.until:
            self.until, self.why = 0.0, ""
            self._save()
            return "Work-hours lock: the freebie pause is over - claiming freebies again.", False
        problem = None
        age = status_age(now, self.status)
        if age is not None and age < STALE_S:
            if not self.seen_lock:
                self.seen_lock = True
                self._save()
                return "Work-hours lock: found the lock task running - watching it from now on.", False
        elif not self.seen_lock:
            return None                  # never installed on this computer (yet): nothing to watch
        elif now - self.started >= STALE_S:
            problem = ("the lock task has been deleted" if age is None
                       else f"the lock task hasn't run for {age / 60:.0f} min (switched off?)")
        if in_hours(now):
            try:
                running = self.procs()
            except Exception:
                running = False
            self.strikes = self.strikes + 1 if running else 0
            if self.strikes >= PARSEC_STRIKES and not problem:
                problem = "Parsec has been running during work hours"
        else:
            self.strikes = 0
        if not problem:
            return None
        end = penalty_end(now)
        if end <= self.until:
            return None                  # already paused at least that long
        self.until, self.why = end, problem
        self._save()
        return f"Work-hours lock: {problem}. Freebies are paused until {when(end)}.", True


def run_in_background(watch, log, alert, stop):
    """Checks every CHECK_S on its own thread (tasklist takes a moment), passing notes to log;
    alert(text) is also called for a new pause."""
    last_open = [0.0]

    def loop():
        while not stop():
            try:
                now = time.time()
                if watch.write and watch.seen_lock and now - last_open[0] >= 60:
                    last_open[0] = now           # looks once a minute, only 16:00-16:20 on weekdays
                    reopen_parsec(now, log)
            except Exception as e:
                log(f"Work-hours lock: couldn't reopen the Parsec app: {e}")
            try:
                note = watch.check(time.time())
                if note:
                    log(note[0])
                    if note[1]:
                        alert(note[0])
            except Exception as e:
                log(f"Work-hours lock check failed: {e}")
            time.sleep(10)
    threading.Thread(target=loop, daemon=True, name="worklock").start()
