"""Heavy pure-Python number crunching (value.purchases: ~5 s on 93k waves, Dec 15), run in a
separate Python process. In a thread it held Python's lock for seconds at a time: the worker
stalled 6-9 s after every new build (missed stars, laggy bombing). A process has its own lock.

The child reads builds/waves from data/ itself (the tracker writes every row as it comes in), so
only a few small settings go across. Call purchases() from a background thread: it blocks until
the child is done. If the child fails, the caller can fall back to calculating in-process."""
import os
import pickle
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _python():
    exe = sys.executable
    if os.path.basename(exe).lower() == "pythonw.exe":      # python.exe: it can pass its result back
        alt = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.exists(alt):
            exe = alt
    return exe


def purchases(marks=None, few_waves=None, metric="wave_end", keep_waves=None, latest=None, timeout=120):
    """value.purchases(...) on the saved data, in a child process. keep_waves: wave numbers to use
    (None = all). latest: also run value.readiness(res, latest) and return that instead."""
    job = {"marks": marks or {}, "few_waves": few_waves, "metric": metric,
           "keep_waves": sorted(keep_waves) if keep_waves is not None else None, "latest": latest}
    p = subprocess.run([_python(), "-I", os.path.join(HERE, "bg_calc.py")], input=pickle.dumps(job),
                       capture_output=True, timeout=timeout, cwd=HERE,
                       creationflags=0x08000000 | 0x00004000)     # no window, below-normal priority
    if p.returncode != 0:
        raise RuntimeError("background calculation failed: " + p.stderr.decode(errors="replace")[-400:])
    return pickle.loads(p.stdout)


def _child():
    sys.path.insert(0, HERE)
    import tracker
    import value
    job = pickle.loads(sys.stdin.buffer.read())
    builds = tracker.load(tracker.BUILDS_CSV)
    waves = tracker.load(tracker.WAVES_CSV)
    if job["keep_waves"] is not None:
        keep = set(job["keep_waves"])
        waves = [w for w in waves if str(w.get("wave", "")).isdigit() and int(w["wave"]) in keep]
    kw = {"marks": job["marks"], "metric": job["metric"]}
    if job["few_waves"] is not None:
        kw["few_waves"] = job["few_waves"]
    res = value.purchases(builds, waves, **kw)
    if job["latest"] is not None:
        res = value.readiness(res, job["latest"])
    sys.stdout.buffer.write(pickle.dumps(res))


if __name__ == "__main__":
    _child()
