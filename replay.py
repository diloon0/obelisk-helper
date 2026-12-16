"""F9 replay: the helper keeps the last KEEP_S seconds of what it saw (every captured frame, at
half size) and a line per tick saying what it was doing. Pressing F9 saves them to
hits/replay_<time>/:
  replay.mp4   the frames in real time, with the clock burned in (a stall shows as a frozen
               picture with a red "frame is N s old" warning)
  ticks.txt    one line per tick: where it ended, how long it took, stars being tracked, ...
  stacks.txt   where every helper thread is right now (names the step if the helper is stuck)
  log_tail.txt the end of the helper's log
F9 is watched on a thread of its own, so it still works when the helper's worker is stuck.
OBS's replay buffer (set up Dec 15) saves its own 30 s video on the same key.

Also: start_obs() starts OBS minimized to the tray with its replay buffer running, if it isn't
running already."""
import collections
import ctypes
import datetime
import os
import subprocess
import sys
import threading
import time
import traceback

import cv2
import numpy as np

KEEP_S = 30.0          # seconds kept
FRAME_GAP = 0.12       # s: at most ~8 frames a second are kept
SCALE = 0.5            # frames are kept at half size (stars, bombs and floors stay easy to see)
VK_F9 = 0x78
VIDEO_FPS = 10


class Replay:
    def __init__(self, out_dir, logfile, on_saved=None):
        self.out_dir, self.logfile, self.on_saved = out_dir, logfile, on_saved
        self.frames = collections.deque()      # (time, jpeg bytes)
        self.ticks = collections.deque()       # (time, text)
        self.lock = threading.Lock()
        self.last_frame = 0.0
        self.saving = False

    # ------------------------------------------------------------ recording
    def add_frame(self, img, t=None):
        """Every captured frame is offered here (cheap: ~8 ms when kept, nothing otherwise)."""
        t = t or time.time()
        if img is None or t - self.last_frame < FRAME_GAP:
            return
        self.last_frame = t
        try:
            small = cv2.resize(img, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_AREA)
            ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 80])
        except Exception:
            return
        if not ok:
            return
        with self.lock:
            self.frames.append((t, buf.tobytes()))
            while self.frames and self.frames[0][0] < t - KEEP_S:
                self.frames.popleft()

    def add_tick(self, text, t=None):
        t = t or time.time()
        with self.lock:
            self.ticks.append((t, text))
            while self.ticks and self.ticks[0][0] < t - KEEP_S:
                self.ticks.popleft()

    # ------------------------------------------------------------ the hotkey
    def watch_key(self):
        """Start the F9 watcher (its own thread)."""
        def run():
            u = ctypes.windll.user32
            was = False
            while True:
                down = bool(u.GetAsyncKeyState(VK_F9) & 0x8000)
                if down and not was and not self.saving:
                    threading.Thread(target=self.save, name="replay-save", daemon=True).start()
                was = down
                time.sleep(0.05)
        threading.Thread(target=run, name="replay-key", daemon=True).start()

    # ------------------------------------------------------------ saving
    def save(self):
        self.saving = True
        try:
            now = time.time()
            stacks = self._stacks()                     # first: where everything is at the moment of F9
            with self.lock:
                frames, ticks = list(self.frames), list(self.ticks)
            d = os.path.join(self.out_dir, f"replay_{datetime.datetime.now():%Y%m%d_%H%M%S}")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "stacks.txt"), "w", encoding="utf-8") as f:
                f.write(stacks)
            with open(os.path.join(d, "ticks.txt"), "w", encoding="utf-8") as f:
                for t, text in ticks:
                    f.write(f"{self._clock(t)}  {text}\n")
            try:
                with open(self.logfile, encoding="utf-8", errors="replace") as f:
                    tail = f.readlines()[-120:]
                with open(os.path.join(d, "log_tail.txt"), "w", encoding="utf-8") as f:
                    f.writelines(tail)
            except Exception:
                pass
            secs = self._video(frames, now, os.path.join(d, "replay.mp4"))
            if self.on_saved:
                self.on_saved(d, len(frames), secs)
        except Exception as e:
            if self.on_saved:
                self.on_saved(None, 0, repr(e))
        finally:
            self.saving = False

    @staticmethod
    def _clock(t):
        return time.strftime("%H:%M:%S", time.localtime(t)) + f".{int(t % 1 * 100):02d}"

    @staticmethod
    def _stacks():
        names = {th.ident: th.name for th in threading.enumerate()}
        out = []
        for tid, fr in sys._current_frames().items():
            out.append(f"--- thread {names.get(tid, tid)}\n" + "".join(traceback.format_stack(fr)))
        return "\n".join(out)

    def _video(self, frames, until, path):
        """Real-time video: VIDEO_FPS frames a second, each showing the latest kept frame."""
        if not frames:
            return 0.0
        first = cv2.imdecode(np.frombuffer(frames[0][1], np.uint8), cv2.IMREAD_COLOR)
        h, w = first.shape[:2]
        vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), VIDEO_FPS, (w, h))
        t0 = frames[0][0]
        i, cur, cur_t = 0, first, frames[0][0]
        t = t0
        while t <= until:
            while i + 1 < len(frames) and frames[i + 1][0] <= t:
                i += 1
                cur = None
            if cur is None:
                cur = cv2.imdecode(np.frombuffer(frames[i][1], np.uint8), cv2.IMREAD_COLOR)
                cur_t = frames[i][0]
            out = cur.copy()
            age = t - cur_t
            label = f"{self._clock(t)}   {t - until:+.1f}s"
            cv2.rectangle(out, (0, 0), (330 if age < 1 else 640, 30), (0, 0, 0), -1)
            cv2.putText(out, label, (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
            if age >= 1:
                cv2.putText(out, f"frame is {age:.1f}s old", (340, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.65,
                            (0, 0, 255), 2)
            vw.write(out)
            t += 1.0 / VIDEO_FPS
        vw.release()
        return until - t0


OBS_EXE = r"C:\Program Files\obs-studio\bin\64bit\obs64.exe"


def start_obs():
    """Start OBS (minimized to the tray, replay buffer on) if it's installed and not running.
    -> a short note for the log, or None if nothing was done."""
    if not os.path.exists(OBS_EXE):
        return None
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq obs64.exe", "/NH"], capture_output=True,
                             text=True, creationflags=0x08000000).stdout
    except Exception:
        return None
    if "obs64.exe" in out.lower():
        return None
    # OBS isn't running, so its "it didn't shut down cleanly" marker is stale: without this, a
    # forced close (or a PC crash) makes the next start wait on a hidden safe-mode question
    sentinel = os.path.join(os.environ.get("APPDATA", ""), "obs-studio", ".sentinel")
    try:
        if os.path.isdir(sentinel):
            for n in os.listdir(sentinel):
                os.remove(os.path.join(sentinel, n))
    except Exception:
        pass
    try:
        subprocess.Popen([OBS_EXE, "--startreplaybuffer", "--minimize-to-tray", "--disable-shutdown-check"],
                         cwd=os.path.dirname(OBS_EXE), creationflags=0x00000008 | 0x00000200)
    except Exception as e:
        return f"Couldn't start OBS: {e!r}"
    return "Started OBS in the tray with its replay buffer running (F9 saves the last 30 s)."
