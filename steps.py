"""Silent timing record of every tap the menu procedures make: hits/step_times.csv.

One row per step: did the tap work, how many tries it took, and how long until the result was seen.
Rows go to a queue and a background thread writes them, so recording never holds a tap up. Nothing is
shown in the helper's log. `python steps.py` prints a summary: the slowest and least reliable steps first.
"""
import csv, os, queue, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "hits", "step_times.csv")
FIELDS = ["when", "procedure", "step", "ok", "tries", "ready_ms", "seen_ms", "looks", "note"]
MAX_BYTES = 4_000_000              # then the file is moved to step_times_old.csv and a new one started
_q = queue.Queue()
_thread = None


def record(procedure, step, ok, tries, ready_ms, seen_ms, looks, note=""):
    """ready_ms: from the start of the step to its first tap. seen_ms: from the tap that worked to its result."""
    global _thread
    _q.put([time.strftime("%Y-%m-%d %H:%M:%S"), procedure, step, int(ok), tries, round(ready_ms, 1),
            round(seen_ms, 1), looks, note])
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_write, daemon=True)
        _thread.start()


_pictured = {}


def picture(top, why, every=600.0):
    """hits/<why>_*.png: the screen as it is when something can't be made out (at most one per `every` s and kind)."""
    if time.time() - _pictured.get(why, 0) < every:
        return
    _pictured[why] = time.time()

    def save():
        import cv2
        import event_collector as ec
        img = ec.capture(top)
        if img is not None:
            cv2.imwrite(os.path.join(os.path.dirname(FILE), f"{why}_{time.strftime('%Y%m%d_%H%M%S')}.png"), img)
    threading.Thread(target=save, daemon=True).start()


def _write():
    while True:
        rows = [_q.get()]
        time.sleep(1.0)                       # gather a few, write once
        while not _q.empty():
            rows.append(_q.get())
        try:
            os.makedirs(os.path.dirname(FILE), exist_ok=True)
            if os.path.exists(FILE) and os.path.getsize(FILE) > MAX_BYTES:
                os.replace(FILE, FILE[:-4] + "_old.csv")
            new = not os.path.exists(FILE)
            with open(FILE, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(FIELDS)
                w.writerows(rows)
        except OSError:
            pass
        for _ in rows:
            _q.task_done()


def summary(path=None):
    """-> [(step, count, worked first time %, median seen ms, 95 % seen ms, failures)], slowest total first."""
    by = {}
    with open(path or FILE, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            by.setdefault(r["step"], []).append(r)
    out = []
    for k, rs in by.items():
        ms = sorted(float(r["seen_ms"]) for r in rs if r["ok"] == "1") or [0.0]
        first = sum(r["ok"] == "1" and r["tries"] in "01" for r in rs)
        out.append((k, len(rs), 100 * first / len(rs), ms[len(ms) // 2], ms[min(len(ms) - 1, int(len(ms) * .95))],
                    sum(r["ok"] != "1" for r in rs)))
    return sorted(out, key=lambda r: -r[1] * r[3])


if __name__ == "__main__":
    print(f"{'step':34}{'count':>6}{'1st try':>9}{'median':>9}{'95 %':>8}{'failed':>8}")
    for k, n, a, m, p, bad in summary(sys.argv[1] if len(sys.argv) > 1 else None):
        print(f"{k:34}{n:6}{a:8.0f}%{m:7.0f}ms{p:6.0f}ms{bad:8}")
