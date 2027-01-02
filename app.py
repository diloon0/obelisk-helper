"""Obelisk Helper - one window for the Idle Obelisk Miner helpers.

 * Floors: spots rainbow floors in the mine and bombs them; fires every bomb now and then.
 * Shooting stars: taps them as they drift by; can keep the game on one star's floor.
 * While you're not in the game: loots lootbugs, claims the Store's free pack, keeps the game open.

Everything happens on the plain mining screen (the mine on the left). Taps go straight to the game
window; your mouse is never moved. The Christmas 2026 event's code (snowflakes, waves, runs, builds)
was taken out on Dec 23 2026; it's kept under the git tag christmas-event-2026.

Keep the game window maximized (the picture recognition is tuned for that size).
"""
import ctypes, ctypes.wintypes as wt, math, os, subprocess, sys, json, time, threading, queue, collections, datetime, winsound
import tkinter as tk
from tkinter import ttk, messagebox
import numpy as np
import cv2
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import front                       # noqa: E402
import event_collector as ec      # noqa: E402
import rainbow_ping as rp         # noqa: E402
import rainbow_fp                 # noqa: E402
import wgc                        # noqa: E402
import replay
import hud                        # noqa: E402
import tracker                    # noqa: E402
import chores                     # noqa: E402
import bombs                      # noqa: E402
import notify                     # noqa: E402
import zones                      # noqa: E402
import logview                    # noqa: E402
import keepgame                   # noqa: E402
import savecheck                  # noqa: E402
import statexport                 # noqa: E402
import worklock                   # noqa: E402
import stars                      # noqa: E402
import menus                      # noqa: E402
import farming, farmtab, gifts, inbox, navigate, offline, phone, readers, todo, todotab, waiting      # noqa: E402
TESTING = "--no-lock" in sys.argv     # developer test copy: never clicks, never writes your files
tracker.WRITE = not TESTING

SETTINGS = os.path.join(HERE, "settings.json")
LOGFILE = os.path.join(HERE, "obelisk_helper.log")
GEMS_CSV = os.path.join(HERE, "data", "gems.csv")             # your gem count about once a minute
GIFTS_CSV = os.path.join(HERE, "data", "gifts.csv")           # the event's gift boxes, and how long it looked for them
HITS = os.path.join(HERE, "hits")
u, k32 = ctypes.windll.user32, ctypes.windll.kernel32



# ============================================================== sounds
def _play(seq, repeat=1, gap=0.3):
    def run():
        for _ in range(repeat):
            for f, d in seq:
                winsound.Beep(f, d)
            time.sleep(gap)
    threading.Thread(target=run, daemon=True).start()


# name -> (notes [(Hz, ms)], times played, pause between repeats in s)
SOUNDS = {
    "Three ascending trills": ([(1319, 120), (1760, 120), (2637, 260)], 3, 0.35),
    "Single trill": ([(1319, 90), (1760, 90), (2637, 200)], 1, 0),
    "Double trill": ([(1319, 90), (1760, 90), (2637, 180)], 2, 0.2),
    "Quick chirp": ([(1760, 70), (2637, 120)], 1, 0),
    "Single ping": ([(1568, 200)], 1, 0),
    "Two-tone ding": ([(988, 150), (1319, 280)], 1, 0),
    "Fanfare": ([(784, 140), (988, 140), (1175, 140), (1568, 380)], 2, 0.25),
    "Short fanfare": ([(784, 110), (988, 110), (1175, 110), (1568, 260)], 1, 0),
    "Falling warning": ([(523, 250), (392, 250), (262, 450)], 2, 0.3),
    "Short warning": ([(523, 180), (392, 180), (262, 300)], 1, 0),
    "Low double buzz": ([(220, 180)], 2, 0.12),
    "Off": ([], 1, 0),
}
# trigger key, label on the Controls tab, default sound (the defaults are the old fixed chimes)
CHIMES = [("floors", "rainbow / golden floor spotted", "Three ascending trills")]


def play_sound(name):
    seq, repeat, gap = SOUNDS.get(name, SOUNDS["Off"])
    if seq:
        _play(seq, repeat=repeat, gap=gap)


def flash(h):
    if h:
        fw = rp.FLASHWINFO(ctypes.sizeof(rp.FLASHWINFO), h, 3 | 12, 0, 0)
        u.FlashWindowEx(ctypes.byref(fw))


# ============================================================== settings
def load_settings():
    s = {"rainbow_ping": True, "geometry": ""}
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            s.update(json.load(f))
    except Exception:
        pass
    return s


def save_settings(s):
    if "--no-lock" in sys.argv:      # developer test copies never touch the real settings
        return
    try:
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2)
    except Exception:
        pass


# ============================================================== engine (worker thread)
class BugSearch(threading.Thread):
    """Looks for a lootbug in one picture, beside the helper's own work: that search takes 0.6-1.4 s, and every
    3 s the helper used to see no stars for that long."""

    def __init__(self, img, L):
        super().__init__(daemon=True, name="lootbug-search")
        self.img, self.L, self.found = img, L, None
        self.start()

    def run(self):
        try:
            self.found = chores.lootbug(self.img, self.L)
        except Exception:                        # no answer: the next search is 3 s away
            pass
        self.img = None


class Engine(threading.Thread):
    """Captures the game several times a second, watches for floors and stars and does the
    chores. Talks to the UI through `events`."""

    def __init__(self, settings):
        super().__init__(daemon=True)
        self.s = settings
        self.events = queue.Queue()
        self.running = False             # Start/Pause (UI button / F8)
        self.dry_run = False
        self.stop_flag = False
        self.leaving = ""                # the pink button: "asked", then "going"
        self.upload_ask = False          # save the game to the cloud at the next chance
        self.rp_templates = rp.load_templates()
        self.ptr = ec.Pointer()
        self.star_tracker, self.last_star_scan, self.stars_caught = stars.StarTracker(), 0.0, 0
        self.status = ""
        # rainbow state
        self.rb_streak, self.rb_last_alert = 0, 0.0
        self.bomb_pending = 0.0          # when a spotted floor is waiting for the auto-bomber
        self.floor_bombed = False
        self.last_slow = 0.0
        self.D = hud.Digits()
        self.keeper = keepgame.Keeper()   # "Keep the game open" (off unless ticked; the home desktop)
        # stops clicking if the game (re)opens on a different save (Dec 21: a fresh save after a restart)
        self.savecheck = savecheck.SaveCheck(savecheck.last_gems(GEMS_CSV), time.time())
        self.game_gone = False
        # the work-hours lock watch (home desktop, settings key work_lock): pauses freebies if got around
        self.worklock = worklock.Watch(os.path.join(HERE, "data", "worklock.json"), write=not TESTING)
        self.clicks = ec.ClickWatch()    # pauses the helper for a few seconds after you click the game
        self.clicks.start()
        self.touching = False
        self.off_mine_since = None       # when the plain mining screen was last lost
        self.next_return_try = 0.0
        self.last_bug_check, self.bug_job = 0.0, None
        self.next_freebie = time.time() + 120     # first Store check 2 minutes after starting
        self.freebie_force = False                # "Claim now" on the Controls tab
        self.next_barrage = time.time() + 120     # the timed fire-all-bombs chore: first 2 min after starting
        self.barrage_force = False                # "Fire now" on the Controls tab
        self.farm = farming.Farm(self.log, lambda text: self.emit("needs_you", text))     # the Farming tab's list
        self.inbox = inbox.Inbox(self.farm, self.log, lambda text: self.emit("needs_you", text))      # and what Augury sends for it
        self.phone = phone.Phone(os.path.join(HERE, "data"), self.log, GEMS_CSV, write=not TESTING)      # the app on the iPhone
        self.farm.on_done, self.phone.farm = self.phone.done, self.farm
        self.todo = todo.Todo(self.log, write=not TESTING)       # the to-do list on the phone, and what it lets the helper buy
        self.farm.on_count, self.phone.todo = self.todo.count_farm, self.todo
        self.stats = statexport.StatExport(self.log)             # the game's own stats, saved about three times a day
        # F9: save the last 30 s of frames + what each tick did (hits/replay_*), even if the worker is stuck
        self.replay = replay.Replay(HITS, LOGFILE, self._replay_saved)
        if "--no-lock" not in sys.argv:
            self.replay.watch_key()

    # ---------------------------------------------------------- helpers
    def emit(self, kind, *data):
        self.events.put((kind,) + data)

    def log(self, msg):
        self.emit("log", msg)

    def _replay_saved(self, folder, n, secs):
        if folder:
            self.log(f"F9: saved the last {secs:.0f} s ({n} frames, what each tick did, and where the helper "
                     f"was at that moment) to hits/{os.path.basename(folder)}.")
        else:
            self.log(f"F9: couldn't save the replay: {secs}")

    def set_status(self, st):
        if st != self.status:
            self.status = st
            self.emit("status", st)

    # ---------------------------------------------------------- main loop
    def run(self):
        key_was = False
        last = 0.0
        if self.s.get("obs_autostart", True) and "--no-lock" not in sys.argv:
            note = replay.start_obs()
            if note:
                self.log(note)
        if self.s.get("work_lock", False) and not TESTING:
            worklock.run_in_background(self.worklock, self.log, lambda t: notify.send("Work-hours lock", t),
                                       lambda: self.stop_flag)
        ec.real_pixels()                             # this thread only: every picture and tap of the helper is made here
        while not self.stop_flag:
            # one tick about every TICK_PERIOD s (at least a 0.06 s rest between ticks): the same pace
            # as before ticks got faster, so the time saved is CPU saved rather than extra captures
            time.sleep(max(0.06, self.TICK_PERIOD - (time.time() - last)))
            now = last = time.time()
            if self.leaving:                             # Kaitlin's button: nothing else happens from now on
                if self.leaving == "asked":
                    self.leaving = "going"
                    self.leave()
                continue
            key = bool(u.GetAsyncKeyState(0x77) & 0x8000)          # F8
            if key and not key_was and "--no-lock" not in sys.argv:
                self.set_running(not self.running)
                self.emit("running", self.running)
            key_was = key
            self.tick_stage = "start"
            try:
                self.tick(now)
            except Exception as e:  # keep the worker alive no matter what
                self.ptr.release()
                self.log(f"Error: {e!r}")
                self.tick_stage = "error"
                self.phone.error(now)
                time.sleep(1)
            stage = self.tick_stage
            self.note_tick(now)
            try:
                self.phone.publish(time.time(), self, stage)
            except Exception as e:                       # never at the cost of the rest of the helper
                if not getattr(self, "said_phone", False):
                    self.said_phone = True
                    self.log(f"Phone: couldn't pass on the status: {e!r}")
        self.ptr.release()

    # ---------------------------------------------------------- the pink button: save, close the game, close the helper
    UPLOAD_S = 30.0       # s at most for the cloud save: Kaitlin is waiting

    def leave(self):
        """Upload the save, close the game. Whatever fails, it goes on to the end."""
        self.ptr.release()
        save, auto, gone, top = "no game", None, True, None
        try:
            top, child = ec.find_windows()
            if top and child:
                self.emit("leaving", "Saving the game to the cloud…")
                self.ptr.top, self.ptr.child = top, child
                save, auto = self.cloud_save(top, time.time() + self.UPLOAD_S)
        except Exception as e:
            self.ptr.release()
            save = "error"
            self.log(f"Cloud save: {e!r}")
        try:
            if top:
                self.emit("leaving", "Closing the game…")
                gone = keepgame.close(top, lambda top: bool(ec.find_windows()[1]))
                if gone:
                    time.sleep(2)                        # the game's own goodbye
            # Always, also without a game window: on Dec 28 the button was pressed while the game was still on its way up, and
            # it opened behind Kaitlin's own game. A start still under way can bring Play Games back once: so look again.
            quit_ = keepgame.quit_player()
            time.sleep(4)
            if not (keepgame.quit_player() and quit_):
                self.log("Kaitlin's button: Google Play Games didn't quit, so it still uses memory.")
        except Exception as e:
            gone = False
            self.log(f"Couldn't close the game: {e!r}")
        self.emit("left", save, auto, gone)

    CLOUD = {"done": "Cloud save: uploaded.", "closed": "Cloud save: not uploaded, the Cloud menu or its button didn't respond.",
             "unread": "Cloud save: not uploaded, the saves' play times couldn't be read.",
             "older": "Cloud save: not uploaded, the save in the cloud has been played longer than this one.",
             "unsure": "Cloud save: tapped Upload, but the cloud's save didn't change.",
             "other save": "Cloud save: not uploaded, the game may be on a different save.",
             "no picture": "Cloud save: not uploaded, the game couldn't be seen.", "late": "Cloud save: not uploaded in time."}

    def cloud_save(self, top, until):
        """-> (what happened: a key of CLOUD, is the game's own auto-save on or None)"""
        word, auto, t = "no picture", None, None
        if self.savecheck.blocking():
            word = "other save"
        else:
            if keepgame.restore(top):
                time.sleep(0.5)
            L = None
            while not L and time.time() < until - 20:
                img = ec.capture(top)
                cv = ec.find_canvas(img) if img is not None else None
                L = ec.Layout(cv) if cv else None
                if not L:
                    time.sleep(0.3)
            L = L or getattr(self, "last_L", None)       # (the Stargazing menu hides what the place is found by)
            if L:
                nav = navigate.Nav(self.ptr, top, L, lambda: time.time() > until, "cloud save")
                try:
                    word, t, auto = nav.upload()
                    nav.home()
                except navigate.Stop:
                    word = "late" if word == "no picture" else word
        self.log(self.CLOUD[word] + (f" Play time {t / 3600:,.1f} h." if word == "done" else ""))
        if auto is False:
            self.log("Cloud save: the game's own Cloud Auto-Save is switched off.")
        return word, auto

    STAR_GAP = 1.5        # s without a look for stars (while they're switched on) worth a diagnostic line

    @property
    def tick_stage(self):
        return self.__dict__.get("_stage", "start")

    @tick_stage.setter
    def tick_stage(self, name):
        """Time spent in each part of the tick, for the star-gap diagnostics."""
        t = time.time()
        prev, t0 = self.__dict__.get("_stage", "start"), self.__dict__.get("_stage_t", t)
        times = self.__dict__.setdefault("gap_times", {})
        times[prev] = times.get(prev, 0.0) + (t - t0)
        self._stage, self._stage_t = name, t

    def note_tick(self, now):
        """Counts where each tick ended (for the star-gap line)."""
        ends = self.__dict__.setdefault("gap_ends", {})
        ends[self.tick_stage] = ends.get(self.tick_stage, 0) + 1
        try:                                               # one line per tick for the F9 replay
            t = time.time()
            bits = [f"{self.tick_stage:<14} {(t - now) * 1000:5.0f} ms", "running" if self.running else "PAUSED"]
            if self.touching:
                bits.append("you're using the game")
            if ec.last_way[0] == "old":
                bits.append(f"old-way picture ({wgc.last_error or wgc.last_reason or '?'})")
            if self.bomb_pending:
                bits.append("floor waiting to be bombed")
            trs = [f"#{tr['id']} seen {t - tr['seen']:.1f}s ago, {len(tr['pts'])} pts, {tr.get('taps', 0)} taps"
                   for tr in self.star_tracker.tracks]
            if trs:
                bits.append("stars: " + "; ".join(trs))
            self.replay.add_tick(" | ".join(bits), t)
        except Exception:
            pass
        self.tick_stage = "between ticks"

    def note_star_look(self):
        """Called as the star tapper takes its look. Since the previous look more than STAR_GAP s
        went by? -> one line in hits/star_gaps.txt: the time spent in each part of the tick in
        between, and where those ticks ended (finds what keeps stars from being tapped)."""
        self.tick_stage = "stars"                          # closes the time of the previous part
        t = time.time()
        gap = t - getattr(self, "star_prev_look", t)
        self.star_prev_look = t
        if gap > self.STAR_GAP:
            times, ends = self.__dict__.get("gap_times", {}), self.__dict__.get("gap_ends", {})
            tm = ", ".join(f"{k} {v:.1f}s" for k, v in sorted(times.items(), key=lambda kv: -kv[1]) if v >= 0.05)
            en = ", ".join(f"{k} x{c}" for k, c in sorted(ends.items(), key=lambda kv: -kv[1]))
            try:
                os.makedirs(HITS, exist_ok=True)
                with open(os.path.join(HITS, "star_gaps.txt"), "a") as f:
                    f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  no star look for {gap:.1f}s"
                            f" | time in: {tm} | ticks ended at: {en}\n")
            except Exception:
                pass
        self.gap_times, self.gap_ends = {}, {}

    def note_capture(self, now):
        """Once a minute: says so in the log if most pictures had to be taken the old, laggy way."""
        if now - getattr(self, "cap_t", 0) < 60:
            return
        was = getattr(self, "cap_was", None)
        self.cap_t, self.cap_was = now, dict(wgc.stats)
        if was is None:
            return
        good, all_ = wgc.stats["grabs"] - was["grabs"], wgc.stats["calls"] - was["calls"]
        slow = all_ >= 20 and good < all_ / 2
        if slow != getattr(self, "cap_slow", False):
            self.cap_slow = slow
            self.log("The smooth way of taking pictures of the game isn't working right now - using the old one, "
                     "which can make the mouse lag" + (f" ({wgc.last_error or wgc.last_reason})."
                                                       if wgc.last_error or wgc.last_reason else ".")
                     if slow else "The smooth way of taking pictures of the game works again.")

    TICK_PERIOD = 0.16
    star_hold = False          # no star taps right now: between the game's "Fire All?" question and the answer
    star_quiet_until = 0.0     # nor until then: a lootbug's popup (it has Buy buttons) may be about to open

    def read_inbox(self, now):
        """Farming instructions sent from Augury (never in work-lock hours: see inbox.py)."""
        if TESTING:
            return
        try:
            self.inbox.check(now)
        except Exception as e:                       # never at the cost of the rest of the helper
            self.inbox.next = now + 300
            self.log(f"Farming: couldn't read the instructions sent to this PC: {e!r}")

    def tick(self, now):
        self.farm.do_orders()
        self.farm.used = self.clicks.last_used
        self.read_inbox(now)
        self.star_hold = False
        self.tick_stage = "no window"
        top, child = ec.find_windows()
        keep = ((self.s.get("keep_game_open", False) or now < self.restart_until) and not self.dry_run and not TESTING
                and (self.running or self.savecheck.held))       # paused by you: a game you close stays closed
        if not top or not child:
            self.ptr.release(); self.set_status("Game window not found"); time.sleep(1)
            self.game_gone = True
            note = self.keeper.missing(now) if keep else None
            if note:
                self.log(note)
            return
        if self.game_gone:                   # the game (re)opened: check its gem count against your save
            self.game_gone = False
            self.savecheck.arm(now)
            self.stats.reopened(now)
        note = self.keeper.seen(now)
        if note:                             # the helper started it: don't click until the save is confirmed
            self.log(note)
            self.savecheck.arm(now, strict=True)
            self.restart_until = min(self.restart_until, now + 180)
        self.ptr.top, self.ptr.child = top, child
        self.clicks.top = top
        self.tick_stage = "no capture"
        img = ec.capture(top)
        if img is None:
            self.ptr.release(); self.set_status("Game minimized - restore it (covered is fine)"); time.sleep(0.5)
            note = self.keeper.minimised(now, top) if keep else None
            if note:
                self.log(note)
            return
        if keep and not self.clicks.touching():     # Play Games opens the game at a smaller size: maximise it
            note = self.keeper.check_maximised(now, top)
            if note:
                self.log(note)
        if self.restart_yours and front.now() == top:            # reopened for the stats: your window goes in front again
            h, self.restart_yours = self.restart_yours, None
            if front.away() >= statexport.HANDS_OFF:
                front.bring(h)
        self.note_capture(now)
        self.tick_stage = "offline gains"
        if self.offline_gains(now, top, img):
            return
        self.tick_stage = "no canvas"
        cv = ec.find_canvas(img)
        if not cv:
            self.replay.add_frame(img)               # so an F9 replay shows what it was looking at
            self.ptr.release(); self.set_status("Can't find the game area"); time.sleep(0.5); return
        L = self.last_L = ec.Layout(cv)
        ec.DRY = self.dry_run
        self.touching = self.clicks.touching()          # the game is the window in front
        left = self.clicks.left_in_front()
        if left and not getattr(self, "said_left", False):
            self.log(f"The game was left in front, but nobody has used the computer for {ec.LEFT_ALONE / 60:.0f} min - carrying on.")
        self.said_left = left
        self.tick_stage = "save check"
        if self.save_check_blocks(now, img, L):
            return
        # a spotted floor first: lootbugs, the freebie and the barrage can wait a few seconds
        self.tick_stage = "bombing"
        if self.bomb_pending and not self.touching:
            waited = now - self.bomb_pending
            self.bomb_pending = 0.0
            if not self.bomber_active():
                pass                                     # the drone button went red: don't bomb
            elif self.dry_run or "--no-lock" in sys.argv:
                self.floor_bombed = True
                self.log("Floor bomber: would bomb this floor now (dry run - nothing tapped).")
            elif waited > 60:
                self.log("Floor bomber: you were using the game for a minute after the floor showed - skipped it.")
            else:
                seq, self.bomb_seq_next = getattr(self, "bomb_seq_next", None), None
                self.bomb_last = time.time()
                self.floor_bombed = True
                self.bd_spotted = now - waited           # for the bomb-timing diagnostics
                self.bombs_off = False
                self.fire_bombs(top, seq)
                if self.bombs_off:
                    self.farm.bombed(time.time(), getattr(self, "bomb_followups", 0) > 0)
                return
        if self.farm.look:                               # Contracts, right after a rainbow bombing: before the chores
            self.tick_stage = "farming list"
            if self.farm_list(now, top, L, img):
                return
        self.tick_stage = "chores"
        if self.do_chores(now, top, img, L):
            return
        self.tick_stage = "farming list"
        if self.farm_list(now, top, L, img):
            return
        self.tick_stage = "resources"
        if self.phone.res_ask and self.phone_resources(now, top, img, L):
            return
        if self.upload_ask and not self.touching and not TESTING:
            self.upload_ask = False
            self.ptr.release()
            self.cloud_save(top, now + self.UPLOAD_S)
            return
        self.tick_stage = "to-do list"
        if self.todo_step(now, top, img, L):
            return
        self.tick_stage = "stats export"
        if self.stats_step(now, top, L):
            return
        self.tick_stage = "gift boxes"
        if self.gift_watch(now, top, img, L):
            return
        self.tick_stage = "back to the mine"
        if not self.running:
            self.off_mine_since = None                   # paused: a menu left open is yours
        elif self.s.get("idle_return_on", True) and now - getattr(self, "home_look_t", 0) > 2:
            self.home_look_t = now
            if self.at_mine(img, L) or (self.gifts_wanted() and menus.SCREENS["event"].ok(img, L)):
                self.off_mine_since, self.said_cant_return = None, False
            else:
                self.off_mine_since = self.off_mine_since or now
                if self.maybe_return_to_mine(now, top, img, L):
                    return

        # floors are watched for the chime *or* the bomber: switching the chime off mustn't stop the bomber
        self.tick_stage = "floor watch"
        self.feed_floor(img, L)
        self.zone_check(now, img, L)
        # re-learn the bomb menu's spots for rapid fire (e.g. after you clicked the game), off the clock
        if (self.bomber_active() and not self.touching and not self.bomb_pending
                and now - getattr(self, "bomb_mem_try", 0) > 10):
            self.bomb_mem_try = now
            keys = [k for k in self.s.get("bomb_seq", []) if k in bombs.BOMBS]
            if keys and not self.bomb_cache_ok(L, keys) and bombs.menu_open(img, L):
                self.remember_bomb_menu(img, L)
        if now - self.last_slow > 1.0:
            self.last_slow = now
            self.tick_stage = "slow checks"
            self.gem_check(img, L)

        # Paused (Dylan, Dec 24): only the floor bomber above and the shooting stars go on
        self.tick_stage = "paused"
        if not self.running:
            self.ptr.release()
            stars_on = self.s.get("stars_on", False)
            if stars_on and not self.savecheck.blocking():        # (the gem count just now may have shown the wrong save)
                self.note_star_look()
                self.star_step(now, img, L)
            on = [t for t, ok in (("shooting stars", stars_on), ("floor bombing", self.bomber_active())) if ok]
            self.set_status("Paused" + (" (except " + " and ".join(on) + ")" if on else ""))
            return
        self.tick_stage = "stars"
        if self.s.get("stars_on", False):
            self.note_star_look()
            self.star_step(now, img, L)
        if self.touching:
            self.set_status("Waiting: you're in the game (click anything else and I carry on)")
        else:
            self.set_status("Running" + (" (dry run)" if self.dry_run else ""))

    # ---------------------------------------------------------- the event's gift boxes (Dylan, Dec 24)
    GIFT_AGAIN, GIFT_GONE = 300.0, 1.5     # s until another try when something doesn't work; s without the box = collected
    GIFT_ROW = 600.0                       # s of watching without a box, then that's noted too
    gift_there = gift_gone = gift_look = None       # the box in view ("seen"/"tapped"), since when it's gone, last look
    gift_secs, gift_rows = 0.0, ()                  # watched since the last row; rows not in the file yet

    def gifts_wanted(self):
        return self.s.get("gifts_on", True) and self.running and not self.dry_run and not TESTING

    def gift_watch(self, now, top, img, L):
        """With nothing else to do, the helper waits on the event's fight screen instead of the Main menu and taps the
        gift boxes that turn up there (gifts.py). Everything else in the event is left alone: only its Event button,
        its Fight tab, the arrow of an open drop-down (it hides items) and the box itself are ever tapped. Chores and
        the farming list close it first; the mine beside it stays in view. -> True if it used the game."""
        if not self.gifts_wanted() or self.touching:
            self.gift_gone = self.gift_look = None
            return False
        here, B = menus.SCREENS["event"].ok(img, L), menus.BUTTONS
        nav = navigate.Nav(self.ptr, top, L, self.clicks.touching, "gifts")
        try:
            if not here:                                 # a box seen before is looked for again once it's back
                self.gift_gone = self.gift_look = None
                return self.open_event(now, nav, img, L)
            if self.gift_look and 0 < now - self.gift_look < 5:
                self.gift_secs += now - self.gift_look
            self.gift_look = now
            if self.gift_secs >= self.GIFT_ROW:
                self.gift_row(now, 0)
            if now < getattr(self, "gift_next", 0):
                return False
            for name in ("event_fight", "event_panel", "event_panel_miner", "event_panel_flakes"):
                spot, fp = B[name]                       # another tab, or a drop-down left open
                if fp.ok(img, L):
                    self.ptr.release()
                    page = menus.SCREENS["event"]
                    boxes = [(*(p.xy.min(0) - 3), *(p.xy.max(0) + 3)) for p in (fp, page)]
                    if not nav.press(name, spot, boxes, lambda im, L_: fp.ok(im, L_) and page.ok(im, L_),
                                     lambda im, L_: page.ok(im, L_) and not fp.ok(im, L_)):
                        self.gift_next = now + self.GIFT_AGAIN
                    return True
            at = gifts.spot(img, L)
            if at is None:
                if self.gift_there:                      # boxes are never replaced: gone means collected
                    self.gift_gone = self.gift_gone or now
                    if now - self.gift_gone > self.GIFT_GONE:
                        how, self.gift_there, self.gift_gone = self.gift_there, None, None
                        self.gift_row(now, 1, "helper" if how == "tapped" else "game or you")
                        self.log(("Collected a gift box from the event" if how == "tapped" else "A gift box in the event "
                                  "was collected without the helper's tap") + f" ({self.gift_total()}).")
                return False
            self.gift_gone, self.gift_there = None, self.gift_there or "seen"
            if now - getattr(self, "star_live_t", 0) < 0.6:
                return False                             # a star first: the box stays
            if self.gift_there != "tapped":
                self.save_shot(img, "gift")
            self.ptr.release()
            if nav.press("gift box", gifts.tap_at(at), [gifts.AREA], lambda im, L_: gifts.spot(im, L_) == at,
                         lambda im, L_: gifts.spot(im, L_) is None):
                self.gift_there = "tapped"
            elif ec.look(top, lambda im: menus.SCREENS["event"].ok(im, L) and gifts.spot(im, L) is None):
                pass                                     # not there any more (Dec 24: the picture was from before the tap
            else:                                        # that took it): counted as soon as it has stayed away
                self.gift_next = now + self.GIFT_AGAIN
                self.log("Tapped a gift box in the event, but it's still there - trying again in 5 min.")
            return True
        except navigate.Stop:
            return True

    def gift_row(self, now, n, how=""):
        """Notes a box, or a stretch of watching without one, in data/gifts.csv. If the file can't be written (open in
        Excel, say), the row waits for the next one."""
        if n or self.gift_secs >= 1:
            row = {"time": tracker._ts(now), "gifts": n, "watched_min": round(self.gift_secs / 60, 1), "collected_by": how}
            self.gift_rows, self.gift_secs = [*self.gift_rows, row], 0.0
        try:
            while self.gift_rows:
                tracker._append(GIFTS_CSV, gifts.FIELDS, self.gift_rows[0])
                self.gift_rows = self.gift_rows[1:]
        except OSError:
            pass

    def gift_total(self):
        try:
            return gifts.total([*tracker.load(GIFTS_CSV), *self.gift_rows])
        except (OSError, ValueError, KeyError):
            return "the gift log can't be read"

    def open_event(self, now, nav, img, L):
        """From the plain mining screen (nothing else open) to the event. -> True if it used the game."""
        if (now < getattr(self, "event_next", 0) or now - getattr(self, "star_live_t", 0) < 0.6
                or not menus.SCREENS["home"].ok(img, L) or not menus.SCREENS["mine"].ok(img, L)):
            return False
        if not menus.BUTTONS["event"][1].ok(img, L):     # over, or something drifts across it
            self.event_gone = getattr(self, "event_gone", None) or now
            if now - self.event_gone > 60 and not getattr(self, "said_event_gone", False):
                self.said_event_gone = True
                self.log("The Event button isn't there (the event is over?), so I'm not looking for gift boxes.")
            return False
        self.event_gone, self.said_event_gone = None, False
        self.ptr.release()
        if nav.tap("event", "event", "open event"):
            self.event_next = time.time() + 1.0          # the next tick's picture may still be from before it opened
        else:
            self.event_next = now + self.GIFT_AGAIN
            self.log("Couldn't open the event to look for gift boxes - trying again in 5 min.")
        return True

    def leave_event(self, top, L):
        """Before a chore that opens menus: back to the plain mining screen if the event is open, or Contracts."""
        pages = [menus.SCREENS[k].at(L) for k in ("event", "contracts")]
        if ec.look(top, lambda im: any(p.ok(im, L) for p in pages), [p.box for p in pages]):
            try:
                navigate.Nav(self.ptr, top, L, self.clicks.touching, "gifts").home()
            except navigate.Stop:
                pass

    def zone_check(self, now, img, L):
        """About once a second: has the mine arrived in the Deep-Sea zone? It counts as arriving after 3
        looks in a row there, and only once another zone was in view for 10 looks before (so a menu
        over the mine, or a passing glitch, isn't leaving it)."""
        if now - getattr(self, "zone_t", 0) < 1.0:
            return
        self.zone_t = now
        d = zones.deep_sea(img, L)
        if d:
            self.zone_in, self.zone_out = getattr(self, "zone_in", 0) + 1, 0
            if self.zone_in >= 3 and getattr(self, "in_deep_sea", None) is not True:
                was, self.in_deep_sea = getattr(self, "in_deep_sea", None), True
                self.emit("deep_sea", was is False)      # False: it was there before the helper looked
        elif d is False and self.mine_showing(img, L):
            self.zone_in, self.zone_out = 0, getattr(self, "zone_out", 0) + 1
            if self.zone_out >= 10:
                self.in_deep_sea = False

    # ---------------------------------------------------------- shooting stars
    def super_star_watch(self, now, img, L):
        """Super stars (1 in 100 stars; one tap catches one) haven't been seen by the helper yet, so
        they aren't tapped. Watch only: while a large, mostly-blue shape is on the mining screen, save
        pictures of it (hits/superstar_*.jpg, at most 3 a second, 40 an hour) so a detector can be
        made from them. Only a blob that drifts steadily counts (rainbow-floor stars and blue rocks don't)."""
        if now < getattr(self, "super_quiet_until", 0):
            return
        x0, y0, x1, y1 = L.box(stars.MINE)
        f = img[y0:y1:2, x0:x1:2]                     # half size is plenty to spot something this big
        hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
        m = cv2.inRange(hsv, (95, 120, 180), (130, 255, 255))
        if cv2.countNonZero(m) < 600:
            return
        n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(m, np.ones((5, 5), np.uint8)), 8)
        prev2, prev = getattr(self, "super_prev2", []), getattr(self, "super_prev", [])
        self.super_prev2, self.super_prev = prev, []
        for i in range(1, n):
            if st[i][4] < 750:
                continue
            bx, by, bw, bh = st[i][:4]
            cx, cy, a = bx + bw / 2, by + bh / 2, st[i][4]
            self.super_prev.append((cx, cy, a))
            # drifting: over the last three looks (0.6 s) a similar blob moved 4-60 px (half size) each
            # time, in about the same direction - blue rocks don't move, and when they're mined or
            # regrow their outline jumps about rather than drifting
            def steady(px, py, pa):
                if not (0.6 <= a / pa <= 1.6 and 4 <= math.hypot(cx - px, cy - py) <= 60):
                    return False
                for qx, qy, qa in prev2:
                    d1, d2 = (cx - px, cy - py), (px - qx, py - qy)
                    l1, l2 = math.hypot(*d1), math.hypot(*d2)
                    if (0.6 <= pa / qa <= 1.6 and 4 <= l2 <= 60 and 0.5 <= l1 / l2 <= 2
                            and (d1[0] * d2[0] + d1[1] * d2[1]) / (l1 * l2) >= 0.8):
                        return True
                return False
            if any(steady(*p_) for p_ in prev):
                hour = int(now // 3600)
                if getattr(self, "super_hour", None) != hour:
                    self.super_hour, self.super_saved = hour, 0
                if self.super_saved == 0:
                    self.log("Something big and blue is drifting on the mining screen (a super star?) - "
                             "saving pictures of it to hits/superstar_*, not tapping it.")
                self.super_saved += 1
                if self.super_saved >= 40:
                    self.super_quiet_until = (hour + 1) * 3600
                try:
                    os.makedirs(HITS, exist_ok=True)
                    cv2.imwrite(os.path.join(HITS, f"superstar_{datetime.datetime.now():%Y%m%d_%H%M%S_%f}.jpg"),
                                img[y0:y1, x0:x1], [cv2.IMWRITE_JPEG_QUALITY, 92])
                except Exception:
                    pass
                break

    def bombs_in_order(self, img, L):
        """Does the picture show everything a rainbow-bombing task sets up: autobomb off, drones pausing on G.Rainbow floors?"""
        return bool(self.farm.bombing() == "rainbow" and img is not None and readers.autobomb_on(img, L) is False
                    and readers.drone_mode(img, L) == "g_rainbow")

    def farm_list(self, now, top, L, img=None):
        """The Farming tab's list: at most one short errand, while you aren't in the game. -> True if it used the game."""
        if not self.running or self.dry_run or TESTING or not (self.farm.on or self.farm.owe_untick):
            return False
        if self.touching:
            self.farm.back_off()                         # confirm floor, bombs and Auto Complete again afterwards
            self.farm.armed = self.bombs_in_order(img, L)     # so a rainbow floor can be bombed the moment you leave
            self.farm.waiting = True
            return False
        self.farm.waiting = False
        if now - getattr(self, "star_live_t", 0) < 0.6 or not self.farm.busy(now):
            return False
        self.ptr.release()
        try:
            return self.farm.step(now, navigate.Nav(self.ptr, top, L, self.clicks.touching, "farming"))
        except navigate.Stop:
            self.log("Farming: you're using the game - stopped what I was doing.")
            self.farm.back_off()
            return True

    def phone_resources(self, now, top, img, L):
        """You asked for all your resources on the phone: read the Resources window's four tabs, once (~2 s).
        Also while paused, like the buttons on the Controls tab, but then a menu you left open is left alone.
        -> True if it used the game."""
        ph = self.phone
        if self.dry_run or TESTING or ph.locked(now):
            ph.res_done(None, "The helper can't do that right now.")
            return False
        if self.touching:
            ph.res_done(None, "The game is in use right now. Try again when it isn't.")
            return False
        if now - getattr(self, "star_live_t", 0) < 0.6 and now - ph.res_ask < 20:
            return False                                 # a star is there to be tapped
        if not self.running and not self.at_mine(img, L):
            ph.res_done(None, "The helper is paused and a menu is open in the game, so it left that alone.")
            return False
        self.ptr.release()
        nav, tabs, error, t0 = navigate.Nav(self.ptr, top, L, self.clicks.touching, "phone"), {}, "", time.perf_counter()
        try:
            for tab in ("star", "bag", "w1", "w2"):
                tabs[tab] = nav.table(tab)
                if not tabs[tab]:
                    error = "Couldn't read the Resources window. Please try again."
                    break
            nav.home()
        except navigate.Stop:
            error = "The game was opened while I was reading. Try again later."
        ph.res_done(None if error else tabs, error)
        self.log(f"Phone: {error}" if error else f"Phone: read all the resources ({time.perf_counter() - t0:.1f} s).")
        return True

    def todo_step(self, now, top, img, L):
        """The phone's to-do list: read the levels in the Stargazing menu (~13 s), or buy one level that's ticked there (~8 s).
        That menu leaves the mine in view, and stars can still be caught there (Dec 30: they drifted by unused), so it goes on.
        Paused: only a look that you asked for, and only from the plain mining screen. -> True if it used the game."""
        td = self.todo
        if td.asked and now - td.asked > todo.PATIENCE:
            td.asked, td.error = 0.0, "The helper didn't get round to it. Please try again."
        if self.dry_run or TESTING or self.savecheck.blocking() or not (self.running or td.asked):
            return False
        if self.touching:
            if td.asked:
                td.asked, td.error = 0.0, "The game is in use right now. Try again when it isn't."
            return False
        if not td.wants(now, self.farm.used) or self.bomb_pending:
            return False
        if now - getattr(self, "star_live_t", 0) < 0.6 and not (td.asked and now - td.asked > 20):
            return False                                 # a star is there to be tapped
        if not self.running and not self.at_mine(img, L):
            td.asked, td.error = 0.0, "The helper is paused and a menu is open in the game, so it left that alone."
            return False
        self.ptr.release()
        try:
            td.step(now, navigate.Nav(self.ptr, top, L, self.clicks.touching, "to-do", lambda: self.menu_stars(top)), self.farm)
        except navigate.Stop:
            self.log("To do: you're using the game - stopped what I was doing.")
            td.next = now + 30
        return True

    def stats_step(self, now, top, L):
        """About three times a day: export the game's stats (statexport.py). Only when nobody has been at the mouse or
        keyboard for 5 minutes: the clipboard and the front window are needed for a moment. -> True if it used the game."""
        if (not self.s.get("stats_export_on", True) or not self.stats.due(now) or not self.running or self.dry_run or TESTING
                or self.savecheck.blocking() or self.touching or self.bomb_pending or now - getattr(self, "star_live_t", 0) < 0.6
                or front.away() < statexport.HANDS_OFF):
            return False
        self.ptr.release()
        try:
            self.stats.step(now, navigate.Nav(self.ptr, top, L, self.clicks.touching, "stats export"))
        except navigate.Stop:
            self.log("Stats export: you're using the game - trying again in 10 minutes.")
        if self.stats.want:
            self.restart_for_stats(top)
        return True

    gains_seen, gains_next = None, 0.0             # the gem count behind the Offline Gains window at the last look; the next look
    gains_failed = 0                               # so many times in a row it didn't react to Confirm

    def offline_gains(self, now, top, img):
        """The game was just (re)opened and shows its Offline Gains window: tap Confirm and then Close, so everything goes on.
        Confirm only once two looks have read a gem count behind it that fits your save (savecheck.py); its second page covers the
        count, and Close changes nothing. -> True while it's being dealt with."""
        if not self.running or self.dry_run or TESTING or self.savecheck.held or self.clicks.touching():
            return False
        L, button = offline.showing(img)
        if not L or now < self.gains_next:
            return bool(L)
        if button == "offline_close":
            return self.gains_tap(now, top, L, button)
        g, was = offline.gems(img, L, self.D), self.gains_seen
        self.gains_seen, self.gains_next = g, now + 1.0
        if g is None:
            msg, stopped = self.savecheck.overdue(now)           # (the usual end: it tells you, and waits)
            if stopped:
                self.stop_for_save(msg)
            return True
        if g != was:
            return True
        ref = self.savecheck.ref
        if ref and ref >= savecheck.MIN_REF and g < ref * savecheck.DROP:
            msg, stopped = self.savecheck.gems(g, now)
            self.stop_for_save(msg)
            return True
        return self.gains_tap(now, top, L, button, f"The game reopened with your save ({g:,} gems).")

    def gains_tap(self, now, top, L, button, note="Closed the game's Offline Gains window."):
        self.ptr.release()
        spot, fp = menus.BUTTONS[button]
        box = [(*(fp.xy.min(0) - 3), *(fp.xy.max(0) + 3))]
        try:
            if navigate.Nav(self.ptr, top, L, self.clicks.touching, "offline gains").press(
                    button[8:], spot, box, lambda im, L_: fp.ok(im, L_), lambda im, L_: not fp.ok(im, L_)):
                self.log(note)
                self.gains_next, self.gains_failed = now + 1, 0
                return True
            self.gains_next, self.gains_failed = now + 30, self.gains_failed + 1
            if self.gains_failed == 1:
                self.log("The game's Offline Gains window doesn't react to its button - trying again every 30 s.")
            # (Dec 31: such a game ignored real clicks too, until all of Play Games was restarted)
            if self.gains_failed == 3 and self.stats.failing and front.away() >= statexport.HANDS_OFF and self.stats.may_restart(time.time()):
                self.log("The game opened without reacting to anything, so I'm restarting it and Google Play Games once more.")
                self.gains_failed = 0
                self.restart_game(top, front.now())
        except navigate.Stop:
            pass
        return True

    restart_until, restart_yours = 0.0, None       # the game was closed for the stats: until then it's kept open; your front window

    def restart_for_stats(self, top):
        """Google Play Games lost the stats, as it does when the game has been open for long: save the game to the cloud, close it
        and start it again (Dylan, Dec 31: fine, even three times a day). The next ticks do the rest: they check that it opened
        on your save, maximise it, put your window back in front, and the export is tried again."""
        self.stats.want, now = False, time.time()
        self.stats.failing = True                                # (so it's tried again when you reopen the game yourself)
        self.stats.next = now + 2 * 3600                         # if it comes to nothing
        self.log("Stats export: Google Play Games didn't pass the stats on, so I'm restarting it and the game.")
        yours = front.now()
        word, _ = self.cloud_save(top, now + self.UPLOAD_S)
        if word in ("older", "other save", "no picture"):        # something's wrong with the save. (Anything else, like no internet,
            self.log("Stats export: the save doesn't look right, so I left the game open. Trying again in 2 hours.")      # is no
            return                                               # reason: the game's own save stays on this computer)
        if front.away() < statexport.HANDS_OFF:
            self.stats.next = now + 600
            self.log("Stats export: you're back, so I left the game open. Trying again later.")
            return
        self.restart_game(top, yours)

    def restart_game(self, top, yours):
        """Closes the game and all of Google Play Games, and starts the game again. yours: the window to put in front afterwards."""
        self.ptr.release()
        if not keepgame.close(top, lambda top: bool(ec.find_windows()[1])):        # ([0] can be any window with the game's name)
            self.log("Stats export: the game didn't close. Trying again in 2 hours.")
            return
        time.sleep(2)                                            # the game's own goodbye
        now = time.time()
        self.stats.restarted(now)
        self.game_gone, self.restart_until, self.restart_yours = True, now + 1800, yours if yours != top else None
        k = self.keeper                                          # from here on as if "Keep the game open" had started it
        k.gone_since, k.last_start, k.starts = now, now, 1
        keepgame.quit_player()
        time.sleep(4)
        try:
            keepgame.start_game()
        except OSError as e:
            self.log(f"Stats export: couldn't start the game again: {e!r}. Trying again in 10 minutes.")

    bombs_off = False                              # did the last fire_bombs() fire anything?

    def _frame_keep(self, top, L):
        """A capture plus its Layout - the given one if the canvas can't be found (the Stargazing
        menu has no mauve top bar; the window hasn't moved in the meantime)."""
        img = ec.capture(top)
        if img is None:
            return None, L
        cv = ec.find_canvas(img)
        if cv:
            L = ec.Layout(cv)
            self.feed_floor(img, L)
        return img, L

    STAR_SCAN = 0.15      # s between star scans (~16 ms of CPU each)
    STAR_TAPS = 3         # taps on one star before giving up on it
    STAR_RETAP = 0.45     # s to wait after a tap before deciding it missed
    STAR_GONE = 0.3       # a caught star vanishes within ~0.15 s of the tap (filmed Dec 15): seen later = missed

    def star_step(self, now, img, L):
        """Shooting stars on the base mining screen: find them (stars.find_stars), follow each one
        (stars.StarTracker) and tap it once it's clearly a drifting star, aimed a little ahead of
        where it's going. Never inside the game's own buttons and panels (stars.NO_TAP). A star
        that vanishes after a tap counts as caught; one still there gets up to STAR_TAPS taps.
        The one thing the helper also does while you're in the game (Dylan, Dec 23) - but then only while
        nothing covers the mine and you aren't holding a mouse button, so it can't end up in your own work.
        It goes on while the helper is paused, too (Dec 24), also only while nothing covers the mine."""
        if now - self.last_star_scan < self.STAR_SCAN:
            return
        self.last_star_scan = now
        T = self.star_tracker
        before = {tr["id"]: tr for tr in T.tracks}
        sup = stars.find_super_stars(img, L) if self.s.get("super_stars_on", True) else []
        tracks = T.update(now, stars.find_stars(img, L) + sup, L)
        for tr in tracks:                                # super stars join the same tracking and tapping
            if tr["seen"] == now and any((tr["pts"][-1][1], tr["pts"][-1][2]) == (x, y) for x, y, _ in sup):
                tr["super"] = True
        alive = {tr["id"] for tr in tracks}
        mx0, my0, mx1, my1 = L.box(stars.MINE)
        edge = 60 * L.s
        for i, tr in before.items():
            if i in alive or not tr.get("taps") or tr.get("dry"):
                continue
            if tr["seen"] > tr["tap_t"] + self.STAR_GONE:     # it was still there after the tap: not this
                continue
            _, x, y = tr["pts"][-1]
            if mx0 + edge < x < mx1 - edge and my0 + edge < y < my1 - edge:   # not just drifted off-screen
                self.stars_caught += 1
                self.emit("star", self.stars_caught)
                what = "a super star!" if tr.get("super") else "a shooting star"
                self.log("Caught " + what + (f" (tap {tr['taps']})." if tr["taps"] > 1 else
                                             ("" if tr.get("super") else ".")))
        test = self.dry_run or "--no-lock" in sys.argv
        if any(T.ready(tr, L) and now - tr["seen"] < 0.5 for tr in tracks):
            self.star_live_t = now                       # chores hold off while a star drifts by
        if self.star_hold or now < self.star_quiet_until:  # follow them, but don't tap this moment
            return
        away = not self.clicks.touching()
        if not away and self.clicks.button_down():
            return
        if not (away and self.running) and not menus.SCREENS["mine"].ok(img, L):       # paused: nobody closes a popup
            return
        for tr in tracks:
            taps = tr.get("taps", 0)
            if taps >= self.STAR_TAPS or now - tr.get("tap_t", 0) < self.STAR_RETAP or not T.ready(tr, L):
                continue
            if taps and tr["seen"] <= tr["tap_t"] + self.STAR_GONE:
                continue          # not seen since the tap: it was caught (the track lingers for a second)
            pt = T.tap_point(tr, now, L)
            if not pt:
                continue
            tr["taps"], tr["tap_t"], tr["tap_pt"] = taps + 1, now, pt
            if test:
                tr["dry"] = True
                if not taps:
                    self.log("Shooting star: would tap it now (dry run - nothing tapped).")
                continue
            if not taps and self.s.get("star_shot", True):      # a picture of each star, for later
                _, x, y = tr["pts"][-1]
                r = int(90 * L.s)
                self.save_shot(img[max(0, y - r):y + r, max(0, x - r):x + r], "star")
            t_tap = time.time()
            self.ptr.tap(*pt)
            try:                                     # tap timing record (hits/, stays on this PC)
                os.makedirs(HITS, exist_ok=True)
                _, lx, ly = tr["pts"][-1]
                with open(os.path.join(HITS, "star_taps.txt"), "a") as f:
                    f.write(f"{t_tap:.3f} track {tr['id']} tap {taps + 1} at {pt[0]},{pt[1]} seen {lx},{ly} "
                            f"@{tr['pts'][-1][0]:.3f} v {T.velocity(tr)[0]:+.0f},{T.velocity(tr)[1]:+.0f}\n")
            except Exception:
                pass
            if taps + 1 == self.STAR_TAPS:
                self.log(f"A shooting star was still there after {self.STAR_TAPS} taps - left it.")
            return                                   # one tap per scan


    def _frame(self, top):
        t = time.time()
        img = ec.capture(top)
        if img is None:
            return None, None
        cv = ec.find_canvas(img)
        if not cv:
            return None, None
        L = ec.Layout(cv)
        self.feed_floor(img, L)
        self.star_glance(t, img, L)
        return img, L

    def star_glance(self, t, img, L):
        """Stars are only on screen for a few seconds, so chores keep an eye on them: every picture a chore takes
        is also searched for stars, and one that's ready is tapped right then (~0.1 s), before the chore's next
        step. Only while nothing covers the mine."""
        if not self.s.get("stars_on", False) or self.savecheck.blocking() or not menus.SCREENS["mine"].ok(img, L):
            return
        stage = self.tick_stage
        self.note_star_look()
        try:
            self.star_step(t, img, L)
        finally:
            self.tick_stage = stage

    def menu_stars(self, top):
        """A look for stars from inside a menu that leaves the mine in view."""
        if time.time() - self.last_star_scan >= self.STAR_SCAN:
            self._frame(top)

    def _rest(self, top, secs):
        """time.sleep for chores, looking for stars meanwhile."""
        end = time.time() + secs
        while (left := end - time.time()) > 0:
            time.sleep(min(left, 0.12))
            if left > 0.2:
                self._frame(top)

    def feed_floor(self, img, L):
        """Every frame captured - also those taken while bombing, farming contracts or claiming the
        freebie - goes to the rainbow-floor check (at most every ~0.2 s). Without this the check
        was blind for 5-10 s after a bombing, so a cleared floor followed by another rainbow floor
        looked like the bombed floor still being there."""
        self.replay.add_frame(img)
        now = time.time()
        if ((self.s.get("rainbow_ping", True) or self.s.get("bomber_on", False) or self.farm.bombing() == "rainbow")
                and now - getattr(self, "last_floor", 0) > 0.05):
            self.last_floor = now
            self.floor_check(img, L)

    def save_check_blocks(self, now, img, L):
        """While the game may be on the wrong save (see savecheck.py): no clicks at all, only the gem
        count is read (to notice when your save is back). -> True if this tick must stop here."""
        sc = self.savecheck
        msg, stopped = sc.overdue(now)
        if msg:
            self.stop_for_save(msg)
        if not sc.blocking():
            return False
        self.ptr.release()
        if now - self.last_slow > 1.0:
            self.last_slow = now
            self.gem_check(img, L)
        self.set_status(sc.status())
        return True

    def stop_for_save(self, msg):
        self.log(msg)
        self.emit("needs_you", msg)
        self.run_before_hold = self.running
        if self.running:
            self.running = False
            self.emit("running", False)

    def set_running(self, on):
        """Start/Pause (the button or F8). Start while stopped for the wrong save = "this save is fine"."""
        if on:
            note = self.savecheck.accept()
            if note:
                self.log(note)
        self.running = on

    def at_mine(self, img, L):
        """Home, the plain mining screen: the mine is in view with no menu open beside it (the right
        side then shows the main menu, which is the only panel without a red X under it)."""
        return bool(self.mine_showing(img, L) and not self.any_x(img, L) and chores.stargazing_button(img, L))

    def any_x(self, img, L):
        """Where to tap the red X of whatever is open, or None: a menu, or the Resources window or floor list. (Those two
        leave the main menu and the floor arrows in view - Dec 26: so a forgotten one passed for the plain mining screen.)"""
        return chores.menu_x(img, L) or menus.button(img, L, "resources_x") or menus.button(img, L, "floors_x")

    def back_to_mine(self, top, L=None):
        """Close whatever menu is open beside the mine (the Store, Contracts, Stargazing, ...) with the
        red X under it, until the plain mining screen shows. -> True if it does. The X is only tapped
        where its picture is recognised; on an unknown screen (a popup) nothing is tapped."""
        for _ in range(4):
            if self.clicks.touching():              # you started using the game: leave it to you
                return False
            img, L = self._frame_keep(top, L)
            if img is None or L is None:
                return False
            if self.at_mine(img, L):
                return True
            x = self.any_x(img, L)
            if not x:                               # maybe still sliding shut: one more look
                time.sleep(0.8)
                img, L = self._frame_keep(top, L)
                if img is None:
                    return False
                x = self.any_x(img, L)
                if not x:
                    return self.at_mine(img, L)
            self.ptr.release()
            self.ptr.tap(*x)
            for _ in range(8):                      # the menu closes within ~1 s: look for up to 2.4 s
                time.sleep(0.3)
                img, L = self._frame_keep(top, L)
                if img is None:
                    return False
                if self.at_mine(img, L):
                    return True
        return False

    def maybe_return_to_mine(self, now, top, img, L):
        """A menu was left open (or something covers the mine) and you aren't in the game: close it, so the game is back on the plain mining screen.
        Only the red X under the menu is ever tapped, and only when it's recognised."""
        if (not self.s.get("idle_return_on", True) or now - self.off_mine_since < 5
                or self.touching or now < self.next_return_try
                or self.dry_run or "--no-lock" in sys.argv):
            return False
        self.next_return_try = now + 60.0       # don't keep trying on a screen we can't handle
        if not self.any_x(img, L):
            if not getattr(self, "said_cant_return", False):
                self.log("The game isn't on the plain mining screen, but I can't see a menu's X button "
                         "(a popup is open?), so I'm leaving it alone.")
                self.emit("needs_you", self.STUCK)
                self.said_cant_return = True
            return False
        self.said_cant_return = False
        self.ptr.release()
        if self.back_to_mine(top, L):
            self.off_mine_since = None
            self.log("Closed the menu that was left open, back to the mine.")
        elif self.clicks.touching():
            self.log("Was closing the open menu, but you switched to the game - stopped.")
        else:
            self.log("Couldn't close the open menu to get back to the mine - will try again later.")
        return True

    STUCK = "The game is stuck off the mining screen (a popup or menu I can't handle) - please take a look."

    # ---------------------------------------------------------- chores: lootbugs, the Store's Freebie
    def wheel(self, top, L, notches, at=(1260, 500)):
        """Mouse-wheel scroll (positive = up) over a point of the game. Unlike a drag, a wheel
        message can't press a button."""
        x, y = L.pt(*at)
        r = wt.RECT(); u.GetWindowRect(top, ctypes.byref(r))
        lp = (((r.top + y) & 0xFFFF) << 16) | ((r.left + x) & 0xFFFF)
        for _ in range(abs(notches)):
            u.PostMessageW(self.ptr.child, 0x020A, ((120 if notches > 0 else -120) & 0xFFFF) << 16, lp)
            time.sleep(0.12)

    def took_over(self):
        """You switched to the game: stop a chore where it is."""
        if self.clicks.touching():
            self.log("You switched to the game - stopped what I was doing and left it to you.")
            return True
        return False

    def do_chores(self, now, top, img, L):
        """Lootbugs, the Store's Freebie and "Fire all bombs", while you aren't in the game. Paused: only what you
        asked for just now with its button on the Controls tab.
        -> True if it did something (the frame is stale then)."""
        if self.dry_run or "--no-lock" in sys.argv or self.touching:
            return False
        if not self.running and not (self.freebie_force or self.barrage_force):
            return False
        if now - getattr(self, "chore_done_t", 0) < 1.0:
            return False                                 # a look for stars between two chores
        # a star drifting across right now: the chores (6-10 s blind) can wait until it's tapped
        if now - getattr(self, "star_live_t", 0) < 0.6:
            self.chore_wait_t = getattr(self, "chore_wait_t", 0) or now
            if now - self.chore_wait_t < 30:
                return False
        self.chore_wait_t = 0
        if self._do_chores(now, top, img, L):
            self.chore_done_t = time.time()
            return True
        return False

    def _do_chores(self, now, top, img, L):
        idle = not self.touching and self.running
        force = self.freebie_force
        if self.s.get("lootbug_on", True) and idle and now - self.last_bug_check > 3:
            # Dec 21 (desktop): a popup that opened after loot_bug stopped waiting stayed open for good,
            # hiding the mine and blocking everything else. Any open lootbug popup is finished
            # off the same way (the two approved Buy All offers, then its X).
            if not menus.SCREENS["mine"].ok(img, L):        # it dims the mine's buttons: no need to search otherwise
                self.last_bug_check = now
                px = chores.lootbug_popup_x(img, L)
                if px:
                    self.log("A lootbug's popup is open - finishing it off.")
                    self.finish_bug_popup(top, img, px)
                    return True
            elif self.bug_job is None:
                self.bug_job = BugSearch(img, L)
            elif not self.bug_job.is_alive():
                job, self.bug_job, self.last_bug_check = self.bug_job, None, now
                same = (job.L.x0, job.L.y0, job.L.s) == (L.x0, L.y0, L.s)
                bug = chores.lootbug_still(img, L, job.found) if job.found and same else None     # seen twice
                if bug:
                    self.leave_event(top, L)
                    if self.took_over():
                        return True
                    self.loot_bug(top, bug)
                    return True
        bforce = self.barrage_force
        if (self.s.get("barrage_on", False) or bforce) and (idle or bforce) and now >= self.next_barrage:
            self.barrage_force = False
            self.fire_barrage(top)
            self.emit("barrage_next", self.next_barrage)
            return True
        if (self.s.get("freebie_on", True) or force) and (idle or force) and now >= self.next_freebie:
            self.freebie_force = False
            if self.worklock.paused(now):
                self.next_freebie = now + 300
                if force:
                    self.log(f"Freebies are paused by the work-hours lock until {worklock.when(self.worklock.until)}.")
                return False
            self.claim_freebie(top, img, L, force)
            self.emit("freebie_next", self.next_freebie)
            return True
        return False

    # Where the lootbug popup's gem-spending buttons ("Buy Checked", and the Buy 1x / Buy All columns
    # down its offer rows) land, in reference px (measured Dec 22 on a saved popup, with a margin).
    # A bug sitting under this is never tapped a second time: if the popup opened late, that tap
    # could buy something.
    BUG_RETAP_DANGER = (390, 440, 745, 990)

    def loot_bug(self, top, bug):
        self.star_quiet_until = time.time() + 60        # until the popup is dealt with
        try:
            self._loot_bug(top, bug)
        finally:                                        # its popup never showed? It may still open
            self.star_quiet_until = time.time() + (5 if self.last_bug_check > time.time() else 0)

    def _loot_bug(self, top, bug):
        self.ptr.release()
        self.ptr.tap(*bug)
        x = None
        taps = 1
        for i in range(20):                          # the popup takes a moment (on the desktop up to ~5 s)
            time.sleep(0.4)
            img, L = self._frame(top)
            x = chores.lootbug_popup_x(img, L) if img is not None else None
            if x:
                break
            # Dec 22 (desktop): the game sometimes ignores a tap until it has had another one (you
            # noticed it too: "click around a little before a click goes through") - overnight about
            # half the first taps on a bug did nothing. So tap it again after ~2 s and ~4 s, but only
            # when a fresh picture shows the bug uncovered in the same spot, no popup at all, and the
            # bug isn't where the popup's Buy buttons would be.
            if i in (4, 9) and img is not None and self.bug_retap_ok(img, L, bug):
                if self.took_over():
                    return
                again = chores.lootbug(img, L)
                self.ptr.tap(*again)
                taps += 1
        if not x:
            self.log(f"Tapped a lootbug {taps}x, but its popup didn't show - will look again shortly.")
            self.last_bug_check = time.time() + 30
            return
        if taps > 1:
            self.log(f"The lootbug's popup opened after {taps} taps.")
        self.finish_bug_popup(top, img, x)

    def bug_retap_ok(self, img, L, bug):
        """True if tapping the lootbug again is safe: it's still visible in the same spot (so nothing
        covers it), the popup isn't showing even faintly, and it isn't under the popup's Buy buttons."""
        if chores.find(img, L, "lootbug_popup")[0] >= 0.5:
            return False
        again = chores.lootbug(img, L)
        if not again or abs(again[0] - bug[0]) > 30 or abs(again[1] - bug[1]) > 30:
            return False
        rx = ec.REF_CX + (again[0] - L.x0) / L.s
        ry = ec.REF_CY + (again[1] - L.y0) / L.s
        x0, y0, x1, y1 = self.BUG_RETAP_DANGER
        return not (x0 <= rx <= x1 and y0 <= ry <= y1)

    def finish_bug_popup(self, top, img, x):
        """The lootbug popup is open (its X at `x`): picture, approved Buy All offers, then close it."""
        if self.s.get("lootbug_shot", True):
            self.save_shot(img, "lootbug")
        if self.s.get("lootbug_buy", True) and not self.buy_bug_offers(top):
            return
        time.sleep(0.5)
        img, L = self._frame(top)
        x = chores.lootbug_popup_x(img, L) if img is not None else None
        if not x:
            self.log("Looted a lootbug; its popup closed by itself.")
            self.emit("lootbug", time.time())
            return
        for _ in range(2):
            self.ptr.tap(*x)                         # only the popup's own X: it also has gem Buy buttons
            time.sleep(1.0)
            img, L = self._frame(top)
            x = chores.lootbug_popup_x(img, L) if img is not None else None
            if not x:
                self.emit("lootbug", time.time())
                self.log("Looted a lootbug and closed its popup.")
                return
        self.last_bug_check = time.time() + 300      # don't keep retrying (and pinging you) every 3 s
        self.log("Looted a lootbug, but couldn't close its popup - please close it.")
        self.emit("needs_you", "A lootbug's popup is still open and I couldn't close it - please close it.")

    def buy_bug_offers(self, top):
        """Buy All on the lootbug popup's offers that earn back more gems than they cost (Game Speed
        2x, Bomb Recharge 10x - asked Dec 21). Nothing else in the popup is ever bought.
        -> False if you took over or the popup changed in a way it can't follow (then it stops)."""
        done = set()
        for _ in range(len(chores.BUG_BUY) + 1):
            look = self.see_bug_offers(top, done)
            if look is None:
                return False
            todo, blocked = look
            for name in blocked:
                self.log(f"Lootbug: {name} is on offer, but its Buy All button can't be seen clearly - not bought.")
            if not todo:
                return True
            name, (x, y) = todo[0]
            if self.took_over():
                return False
            self.ptr.tap(x, y)
            done.add(name)
            time.sleep(1.2)
            img, L = self._frame(top)
            if img is None or not chores.lootbug_popup_x(img, L):
                self.log(f"Lootbug: tapped Buy All for {name}, and the popup changed - check that it went through.")
                return False
            look = self.see_bug_offers(top, done - {name}, (img, L))
            if look is None:
                return False
            if any(n == name for n, _ in look[0]):
                self.log(f"Lootbug: tapped Buy All for {name}, but it didn't go through (still listed) - not trying again.")
            else:
                self.log(f"Lootbug: bought {name} (Buy All).")
        return True

    BUG_OFFER_WAIT = 4.0       # s for the loot's messages to fly off the popup (they take ~1)

    def see_bug_offers(self, top, done, frame=None):
        """Look at the lootbug popup until nothing covers its Buy All heading or a wanted offer's button any more.
        -> ([(name, button)] that can be bought, [names on offer whose button stayed covered]), without the ones in `done`;
        None if you took over or the popup can't be seen."""
        end = time.time() + self.BUG_OFFER_WAIT
        while True:
            if self.took_over():
                return None
            img, L = frame or self._frame(top)
            frame = None
            if img is None:
                return None
            todo, blocked, clear = chores.lootbug_offers(img, L)
            todo, blocked = [o for o in todo if o[0] not in done], [n for n in blocked if n not in done]
            if clear and not blocked:
                return todo, []
            if time.time() > end or not chores.lootbug_popup_x(img, L):
                if not clear and not blocked:
                    self.log("Lootbug: couldn't see the popup's offers clearly - not buying anything more.")
                if self.s.get("lootbug_shot", True):
                    self.save_shot(img, "lootbug_covered")
                return todo, blocked
            time.sleep(0.25)

    def fire_bombs(self, top, seq=None):
        """The floor auto-bomber: open the bomb menu if it's closed, then for each bomb picked on the
        Controls tab select it (checked by its yellow frame) and press Fire. Every tap is on
        something recognised by picture; Fire All and the fire-mode button are never pressed."""
        seq = [k for k in (seq or self.s.get("bomb_seq", ["transmuter", "plenty"])) if k in bombs.FLOOR_CHOICES]
        if not seq:
            return
        self.ptr.release()
        t0 = time.time()
        self.bd = []                                   # diagnostics: what each step took (hits/bomb_diag.txt)
        left = self.rapid_fire(top, seq, t0)
        self.star_hold = False
        if left is not None:                            # fired from memory
            if not left:
                self.bomb_diag(t0)
                self.preselect(top)
                return
            seq = left                                  # these didn't go off: the careful way below
            self.bd.append("careful: " + ", ".join(bombs.BOMBS[k][0] for k in seq))
        img, L = self.open_bomb_menu(top, "Floor bomber", "didn't bomb this floor")
        self.bd.append(f"menu {time.time() - t0:.2f}s")
        if img is None:
            self.bomb_diag(t0, "menu not opened")
            return
        fired = []
        for i, key in enumerate(seq):
            if self.took_over():
                return
            if key == "basic_all":                          # every Basic Bomb at once
                img, L, res = self.fire_all_of(top, img, L, "basic", "Floor bomber")
                if res == "stop":
                    return
                if res == "fired":
                    fired.append("all the Basic Bombs")
                continue
            name = bombs.BOMBS[key][0]
            img, L, ok = self.select_bomb(top, img, L, key, "Floor bomber")
            if img is None:
                return
            if not ok:
                continue
            if self.took_over():
                return
            pt, kind = bombs.fire_button(img, L)
            if kind in ("fire_all", "fire_slow") or bombs.fire_mode(img, L)[1] in ("all", "slow"):
                self.bd.append(f"{name}: fire mode wasn't single (caught)")
                img, L = self.single_fire_mode(top, img, L, name)
                if img is None:
                    return
                pt, kind = bombs.fire_button(img, L)
                if kind != "fire" or bombs.fire_mode(img, L)[1] != "single":
                    self.log(f"Floor bomber: couldn't switch the {name} to single fire - didn't fire it.")
                    self.emit("needs_you", f"The {name} is set to Fire All / Fire Slow and I couldn't switch it to single "
                                           "fire (the rabbit), so the floor bomber didn't fire it.")
                    continue
            if not pt:
                self.bomber_stuck(f"Floor bomber: no Fire button showing for the {name} - skipped it.")
                continue
            self.ptr.tap(*pt)  # standard 0.05 s hold (checked and retried)
            self.bd.append(f"{name} fired @{time.time() - t0:.2f}s")
            fired.append(name)
            if i == len(seq) - 1:
                break                                  # nothing follows: no need to wait
            time.sleep(0.15)
            img, L = self._frame(top)
            if img is None:
                break
        if fired:
            runs = []                                  # "Infinity Bomb x3" rather than the name three times
            for n in fired:
                if runs and runs[-1][0] == n:
                    runs[-1][1] += 1
                else:
                    runs.append([n, 1])
            self.bombs_off = True
            self.log("Floor bomber fired: " + ", then ".join(n + (f" x{c}" if c > 1 else "") for n, c in runs) + ".")
        self.bomb_diag(t0)
        self.preselect(top)

    def bomb_diag(self, t0, note=""):
        """One line per bombed floor in hits/bomb_diag.txt: how long each step took and whether a
        check caught something (a select tap that didn't take, a wrong fire mode). Watch-only."""
        try:
            spot = getattr(self, "bd_spotted", 0) or t0
            line = (f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  spotted->start {t0 - spot:.2f}s | "
                    + " | ".join(getattr(self, "bd", [])) + (f" | {note}" if note else "")
                    + f" | total {time.time() - t0:.2f}s\n")
            os.makedirs(HITS, exist_ok=True)
            with open(os.path.join(HITS, "bomb_diag.txt"), "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            pass

    RAPID_GAP = 0.1        # s between the rapid-fire taps (select / Fire)

    def bomb_cache_ok(self, L, keys):
        """The remembered bomb-menu spots are still trustworthy: same game layout, every bomb needed
        is remembered, and nothing has happened since that could have moved or changed them (you
        clicking the game, the "fire all bombs" barrage), and they're under 10 minutes old."""
        c = getattr(self, "bomb_cache", None)
        return bool(c and c["layout"] == (L.pt(0, 0), round(L.s, 4)) and all(k in c["slots"] for k in keys)
                    and c["t"] > self.clicks.last_used and c["t"] > getattr(self, "barrage_last", 0)
                    and time.time() - c["t"] < 600)

    def remember_bomb_menu(self, img, L):
        """Find (the slow way) the spots of every bomb the floor bomber may fire and the Fire button,
        for rapid_fire(). Only while the menu is open in single-fire mode."""
        keys = set(self.s.get("bomb_seq", [])) | {self.s.get("bomb_followup", "")}
        keys = [k for k in keys if k in bombs.BOMBS]
        pt, kind = bombs.fire_button(img, L)
        if kind != "fire" or not pt:
            return
        slots = {}
        for k in keys:
            sc, loc = bombs.find_bomb(img, L, k)
            if sc < 0.9:
                return
            t = chores.tpl(bombs.BOMBS[k][1], L.s)
            slots[k] = (loc, (loc[0] + t.shape[1] // 2, loc[1] + t.shape[0] // 2))
        self.bomb_cache = {"t": time.time(), "layout": (L.pt(0, 0), round(L.s, 4)), "slots": slots, "fire": pt}

    def rapid_fire(self, top, seq, t0):
        """Fire the floor bomber's bombs from remembered spots: select / Fire taps RAPID_GAP apart,
        with no searching or waiting in between, then one check afterwards that every bomb's slot
        changed (its count went down). -> None if it couldn't be done this way (nothing tapped),
        else the list of bombs that didn't go off (the careful way fires those)."""
        if any(k not in bombs.BOMBS for k in seq):
            return None
        self.star_hold = True                             # under a second, and these floors don't wait
        img, L = self._frame(top)
        if img is None or not self.bomb_cache_ok(L, seq):
            return None
        c = self.bomb_cache
        slots, fire = c["slots"], c["fire"]
        # still exactly as remembered? every icon in its spot, and a plain Fire button (= single fire)
        if any(bombs.icon_at(img, L, k, slots[k][0]) < 0.85 for k in set(seq)) or bombs.fire_at(img, L, fire) < 0.85:
            self.bomb_cache = None
            self.bd.append("rapid: menu not as remembered")
            return None
        before = {k: bombs.patch_at(img, L, slots[k][0]) for k in set(seq)}
        cur = first = next((k for k in set(seq) if bombs.ring_selected(img, L, slots[k][0])), None)
        if self.took_over():
            return []
        taps = []
        for i, key in enumerate(seq):
            if key != cur:
                self.ptr.tap(*slots[key][1], hold=0.05)
                time.sleep(self.RAPID_GAP)
                cur = key
            self.ptr.tap(*fire, hold=0.05)
            taps.append(f"{bombs.BOMBS[key][0]} @{time.time() - t0:.2f}s")
            if i < len(seq) - 1:
                time.sleep(self.RAPID_GAP)
        self.bd.append("rapid: " + ", ".join(taps))
        time.sleep(0.25)                                  # then check: each bomb's count should have gone down
        img2, L2 = self._frame(top)
        if img2 is None:
            return []
        missed = [k for k in dict.fromkeys(seq) if not bombs.slot_differs(before[k], bombs.patch_at(img2, L2, slots[k][0]))]
        # Now and then the game doesn't use up a bomb it fires (about 1 in 6). Dec 18: a "missed" Bomb of
        # Plenty whose count stayed at 198 still gave its 9x ores - and then a second one was fired for
        # nothing. So when the yellow frame shows our taps arrived (it moved to the last bomb), a count
        # that stayed the same is a free bomb, not a miss.
        free = []
        if missed and first != seq[-1] and bombs.ring_selected(img2, L2, slots[seq[-1]][0]):
            free, missed = missed, []
        if bombs.button_colour(img2, L2, fire) == "orange":
            self.bomb_cache = None                         # asking to confirm a Fire All: not ours - leave it
            self.log("Floor bomber: the Fire button is asking to confirm (Fire All?) - didn't press it.", "warn")
            return []
        names = [bombs.BOMBS[k][0] for k in seq]
        runs = []
        for n in names:
            if runs and runs[-1][0] == n:
                runs[-1][1] += 1
            else:
                runs.append([n, 1])
        self.bombs_off = True
        self.log("Floor bomber fired: " + ", then ".join(n + (f" x{k}" if k > 1 else "") for n, k in runs)
                 + (" (rapid)." if not missed else f" (rapid; {', '.join(bombs.BOMBS[k][0] for k in missed)} "
                    "didn't seem to go off - trying the careful way)."))
        self.bd.append(f"verified @{time.time() - t0:.2f}s" + (f", missed {missed}" if missed else ", all fired")
                       + (f", free {free}" if free else ""))
        if missed:
            self.bomb_cache = None
            return [k for k in seq if k in missed]
        return []

    def preselect(self, top):
        """Select the floor bomber's first bomb now (one tap, only while the bomb menu is open), so
        the next floor goes straight to Fire. Selecting never fires anything."""
        seq = self.s.get("bomb_seq", ["transmuter", "plenty"])
        key = seq[0] if seq else None
        if not self.s.get("bomber_on", False) or key not in bombs.BOMBS or self.took_over():
            return
        time.sleep(0.15)                               # let the Fire press land first
        img, L = self._frame(top)
        if img is None or not bombs.menu_open(img, L):
            return
        if not self.bomb_cache_ok(L, [k for k in seq if k in bombs.BOMBS]):
            self.remember_bomb_menu(img, L)            # for the next floor's rapid fire (~0.3 s, off the clock)
        if bombs.selected(img, L, key):
            return
        p = bombs.bomb_tap_point(img, L, key)
        if p:
            self.ptr.tap(*p, hold=0.05)

    def open_bomb_menu(self, top, who, why):
        """Open the mine's bomb menu (tapping the bomb-pot button only while it shows as closed).
        -> the latest (img, L), or (None, None) if it couldn't be opened (you're told why)."""
        img, L = self._frame(top)
        if img is None:
            return None, None
        if bombs.menu_open(img, L):
            return img, L
        b, state = bombs.menu_button(img, L)
        if state != "closed":                  # tapping it while open would close the menu
            self.bomber_stuck(f"{who}: can't see the bomb menu or its (closed) button - {why}.")
            return None, None
        self.ptr.tap(*b)  # standard 0.05 s hold (checked and retried)
        for _ in range(8):
            time.sleep(0.3)
            img, L = self._frame(top)
            if img is not None and bombs.menu_open(img, L):
                return img, L
        self.bomber_stuck(f"{who}: tapped the bomb button but the menu didn't open - {why}.")
        return None, None

    def select_bomb(self, top, img, L, key, who):
        """Select a bomb in the open menu (checked by its yellow frame): the first tap plus two
        retries. -> (img, L, selected?); img is None if you took over or the game was lost."""
        name = bombs.BOMBS[key][0]
        bd = getattr(self, "bd", None) if who == "Floor bomber" else None
        if bombs.selected(img, L, key):
            if bd is not None:
                bd.append(f"{name}: already selected")
            return img, L, True
        for attempt in range(3):
            if attempt and self.took_over():
                return None, None, False
            tf = time.time()
            p = bombs.bomb_tap_point(img, L, key)      # found again each time, in the latest frame
            find_ms = 1000 * (time.time() - tf)
            if not p:
                break
            self.ptr.tap(*p)  # standard 0.05 s hold (checked and retried)
            tt = time.time()
            for n in range(18):                        # ~1.5 s, checked often
                time.sleep(0.08)
                img, L = self._frame(top)
                if img is None:
                    return None, None, False
                if bombs.selected(img, L, key):
                    if attempt:
                        self.log(f"{who}: the {name} got selected on try {attempt + 1}.")
                    if bd is not None:
                        bd.append(f"{name}: find {find_ms:.0f}ms, selected on try {attempt + 1}, "
                                  f"seen {time.time() - tt:.2f}s after the tap ({n + 1} checks)")
                    return img, L, True
            if bd is not None:
                bd.append(f"{name}: try {attempt + 1} not selected after 1.5s (caught)")
        if not bombs.bomb_tap_point(img, L, key):
            self.bomber_stuck(f"{who}: can't see the {name} in the bomb menu - skipped it.")
        else:
            self.bomber_stuck(f"{who}: tapped the {name} 3 times but it didn't get selected - skipped it.")
        return img, L, False

    def fire_all_of(self, top, img, L, key, who, restore=True):
        """Fire every bomb of one kind: select it, switch its mode button to the mushroom cloud
        (Fire All), press Fire All, wait for the button to turn orange (the game asks to confirm),
        press it again, then switch the mode back to single fire. Each press is checked on screen
        and retried if it didn't register. With restore=False the mode is left on Fire All (the
        barrage fires several kinds in a row and switches back once at the end; the mode is shared
        by all bombs, so the next kind is already on Fire All and needs no taps).
        -> (img, L, 'fired' | 'none' | 'failed' | 'stop')."""
        self.star_hold = False
        name = bombs.BOMBS[key][0]
        back = (lambda img, L: self.set_fire_mode(top, img, L, name, "single", who)) if restore \
            else (lambda img, L: (img, L))
        img, L, ok = self.select_bomb(top, img, L, key, who)
        if img is None:
            return None, None, "stop"
        if not ok:
            return img, L, "failed"
        img, L = self.set_fire_mode(top, img, L, name, "all", who)
        if img is None:
            return None, None, "stop"
        pt = bombs.fire_all_button(img, L)
        if not pt:
            self.bomber_stuck(f"{who}: couldn't switch the {name} to Fire All - didn't fire it.")
            img, L = back(img, L)
            return img, L, ("stop" if img is None else "failed")
        before = bombs.slot_patch(img, L, key)

        def slot_changed():
            return bombs.slot_differs(before, bombs.slot_patch(img, L, key))
        asked = False
        self.star_hold = True                           # a tap elsewhere could cancel the question
        for attempt in range(3):                        # press Fire All until it asks to confirm
            if self.took_over():
                return None, None, "stop"
            if bombs.button_colour(img, L, pt) != "orange":
                self.ptr.tap(*pt)  # standard 0.05 s hold (checked and retried)
            for _ in range(15):                         # ~1.2 s, checked often
                time.sleep(0.08)
                img, L = self._frame(top)
                if img is None:
                    return None, None, "stop"
                if bombs.button_colour(img, L, pt) == "orange":
                    asked = True
                    break
            if asked:
                break
            if slot_changed():
                self.star_hold = False
                # with a single bomb left the game fires it straight away, without asking
                self.log(f"{who}: fired the last {name} (the game didn't ask to confirm a single one).")
                img, L = back(img, L)
                return img, L, ("stop" if img is None else "fired")
        self.star_hold = asked
        if not asked:
            self.log(f"{who}: pressed Fire All for the {name} 3 times but it never asked to confirm - "
                     "probably none left, so nothing fired.")
            img, L = back(img, L)
            return img, L, ("stop" if img is None else "none")
        fired = False
        for attempt in range(3):                        # confirm (the orange button) until it fires
            if self.took_over():
                return None, None, "stop"
            if bombs.button_colour(img, L, pt) != "orange":
                fired = True                            # no longer asking: the confirm went through
                break
            self.ptr.tap(*pt)  # standard 0.05 s hold (checked and retried)
            for _ in range(25):                         # ~2 s, checked often
                time.sleep(0.08)
                img, L = self._frame(top)
                if img is None:
                    return None, None, "stop"
                if bombs.button_colour(img, L, pt) != "orange":
                    fired = True
                    break
            if fired:
                break
        self.star_hold = False
        if fired:
            after = bombs.slot_patch(img, L, key)
            changed = before is None or after is None or bombs.slot_differs(before, after)
            self.log(f"{who}: fired all the {name}s" + ("." if changed else
                     " (the button stopped asking to confirm, though its slot looks the same)."))
        else:
            self.bomber_stuck(f"{who}: the {name}'s Fire All kept asking to confirm after 3 presses - "
                              "left it; please take a look.")
        img, L = back(img, L)
        if img is None:
            return None, None, "stop"
        return img, L, ("fired" if fired else "failed")

    def fire_barrage(self, top):
        """The timed chore: fire every bomb of each kind in bombs.BARRAGE (Infinity, D20, Battery,
        Cherry, Gem), in that order."""
        self.barrage_last = time.time()                # it switches fire modes: re-learn the bomb menu
        every = float(self.s.get("barrage_every_min", 10)) * 60
        self.next_barrage = time.time() + every
        if self.dry_run or "--no-lock" in sys.argv:
            self.log("Fire all bombs: would fire them now (dry run - nothing tapped).")
            return
        self.ptr.release()
        img, L = self.open_bomb_menu(top, "Fire all bombs", "will try again next time")
        if img is None:
            self.next_barrage = time.time() + min(every, 300)
            return
        done, empty = [], []
        t0 = time.time()
        for key in bombs.BARRAGE:
            # Fire All is switched on for the first kind and left on: the mode is shared, so the
            # later kinds only need selecting (set_fire_mode just checks it's still Fire All)
            img, L, res = self.fire_all_of(top, img, L, key, "Fire all bombs", restore=False)
            if res == "stop":
                self.next_barrage = time.time() + min(every, 300)
                return
            if res == "fired":
                done.append(bombs.BOMBS[key][0])
            elif res == "none":
                empty.append(bombs.BOMBS[key][0])
        img, L = self.set_fire_mode(top, img, L, "bombs", "single", "Fire all bombs")   # back to single, once
        if img is None:
            return
        self.barrage_last = time.time()
        self.log("Fire all bombs: done - " + (", ".join(done) if done else "nothing fired")
                 + (f" (none left: {', '.join(empty)})" if empty else "") + f" ({time.time() - t0:.0f} s).")
        self.preselect(top)

    FLOOR_BTN_AREA = (790, 480, 862, 650)    # the mine's floor arrows (double, up, down, Auto)

    def bomber_stuck(self, text):
        """The bomber couldn't do a step: tell you (warning bar + "Something needs you"), so we can
        see whether it keeps happening."""
        img = self._frame(self.ptr.top)[0] if self.ptr.top else None
        if img is not None:
            self.save_shot(img, "bomber")              # hits/bomber_*.png: what the screen looked like
        self.emit("needs_you", text)

    def single_fire_mode(self, top, img, L, name):
        return self.set_fire_mode(top, img, L, name, "single", "Floor bomber")

    def set_fire_mode(self, top, img, L, name, want, who):
        """Tap the fire-mode button until it shows `want` ('single' = the rabbit, 'all' = the
        mushroom cloud, 'slow' = the turtle; it cycles in that order). Only tapped where one of its
        three pictures was recognised; at most 4 taps.
        -> the latest (img, L), or (None, None) if you took over or the game was lost."""
        spot, mode = bombs.fire_mode(img, L)
        if mode is None or mode == want:
            return img, L
        for _ in range(5):
            if self.took_over():
                return None, None
            was = mode
            self.ptr.tap(*spot)  # standard 0.05 s hold (checked and retried)
            # wait for the button to actually show a different mode before deciding anything: the
            # game can take a moment to redraw it, and tapping again too soon skips past a mode
            got = None
            for _ in range(22):                         # ~1.8 s, checked often
                time.sleep(0.08)
                img, L = self._frame(top)
                if img is None:
                    return None, None
                got, mode = bombs.fire_mode(img, L)
                if mode is not None and mode != was:
                    break
            if mode == want:
                if want == "single" and who == "Floor bomber":
                    self.log(f"Floor bomber: switched the {name} back to single fire.")
                return img, L
            if mode is None or (got and abs(got[0] - spot[0]) + abs(got[1] - spot[1]) > 10 * L.s):
                break                                   # the button isn't recognised where it was: stop
            # (still the same mode after ~1.8 s: the tap was lost - the next pass taps again)
        return img, L

    def claim_freebie(self, top, img, L, force=False):
        every = float(self.s.get("freebie_every_min", 50)) * 60
        self.next_freebie = time.time() + 300                  # if anything below fails: retry in 5 min
        sb = chores.store_button(img, L)
        if not sb:
            self.log("Time to claim the Store's Freebie, but I can't see the Store button - will try again in 5 min.")
            return
        if not force and not chores.store_has_freebies(img, L):
            self.next_freebie = time.time() + every
            return                                             # nothing banked: don't open the Store
        self.ptr.release()
        self.leave_event(top, L)
        if self.took_over():
            return
        opened = False
        for attempt in range(3):                    # make sure the Store really opened before searching it
            if attempt and self.took_over():
                return
            self.ptr.tap(*sb)  # standard 0.05 s hold (checked and retried)
            for _ in range(8):
                self._rest(top, 0.25)
                img, L = self._frame(top)
                if img is None:
                    return
                if chores.store_open(img, L):
                    opened = True
                    break
            if opened:
                break
            sb = chores.store_button(img, L) or sb
        if not opened:
            self.save_shot(img, "store_fail")
            self.log("Tapped the Store button 3 times but the Store didn't open - will try again in 5 min.")
            return
        time.sleep(0.5)
        res, prev, direction, steps, closed = None, None, -3, 0, False
        while steps < 30:
            if self.took_over():
                return
            img, L = self._frame(top)
            if img is None:
                return
            if not chores.store_open(img, L):           # the Store closed (or something covered it): stop
                self.save_shot(img, "store_closed")      # Dec 22: 3 of these this morning on the desktop - why?
                self.log("The Store closed while I was looking for the Freebie Pack - will try again in 5 min.")
                closed = True
                break
            res = chores.freebie(img, L)
            if res:
                break
            y = chores.freebie_row_y(img, L)
            if y is not None:                                  # row partly hidden at an edge: nudge it in
                self.wheel(top, L, 1 if y < 500 else -1)
            else:
                # Only the Store's own list: the mine beside it never stands still. (Jan 1: with the whole picture compared, the
                # bottom of the list wasn't noticed, and every try ran out of steps there.)
                small = chores.store_list(img, L)
                if prev is not None and np.abs(small - prev).mean() < 1.0:
                    if direction > 0:
                        break                                  # bottom and top both seen: not there
                    direction = 3                              # hit the bottom: search upwards
                prev = small
                self.wheel(top, L, direction)
            self._rest(top, 0.7)
            steps += 1
        if closed:
            pass
        elif not res:
            if img is not None:
                self.save_shot(img, "store_fail")          # hits/store_fail_*.png: what the Store looked like
            self.log("Opened the Store but couldn't find the Freebie Pack - will try again in 5 min.")
        elif not res[1]:
            self.next_freebie = time.time() + every
            self.log("Checked the Store: no freebies to claim yet.")
        else:
            # Dec 22 (desktop): with several freebies banked ("Banked: 10/18") one tap claims one and the
            # button stays green. So keep tapping while it's still a green Claim button AND the Banked
            # counter changed after the last tap (proof that tap claimed one); stop at the first tap
            # that changed nothing. Each tap is re-checked by chores.freebie (label + green Claim button).
            claimed, before = 0, chores.freebie_banked(img, L)
            first_img = img
            after = res
            self.next_freebie = time.time() + every
            misses = 0
            for _ in range(22):
                if self.took_over():
                    return
                self.ptr.tap(*after[0])
                # Dec 22: a claim shows a reward notice ("+11 Gems, +1 Item Chest, ...") that dims the
                # Freebie row for a few seconds, so the row isn't recognised right away: keep looking
                for _w in range(14):
                    self._rest(top, 0.5)
                    img, L = self._frame(top)
                    after = chores.freebie(img, L) if img is not None else None
                    if after and (not after[1] or _w >= 2):
                        break
                if after and not after[1]:
                    claimed += 1                            # the button went dark: none left
                    break
                now_banked = chores.freebie_banked(img, L) if after else None
                if not after:
                    break
                if not chores.banked_changed(before, now_banked):
                    # like lootbugs, the game sometimes ignores a tap: one more try on the
                    # (just re-checked, free) Claim button before giving up
                    misses += 1
                    if misses > 1:
                        break
                    continue
                misses = 0
                claimed += 1
                before = now_banked
            if not claimed and img is not None:
                self.save_shot(first_img, "freebie_before")   # hits/: the Store before and after the taps
                self.save_shot(img, "freebie_after")
            if after and not after[1]:
                self.emit("freebie_claimed", time.time())
                self.log("Claimed the Store's Freebie Pack." if claimed <= 1 else
                         f"Claimed the Store's Freebie Pack ({claimed} taps).")
            elif claimed:
                self.emit("freebie_claimed", time.time())
                self.log(f"Claimed {claimed} banked freebie{'s' if claimed != 1 else ''}; some may be left for next time.")
            else:
                self.log("Tapped the Freebie's Claim button, but couldn't confirm it was claimed.")
        if not self.took_over():
            time.sleep(0.5)
            if not self.back_to_mine(top, L) and not self.clicks.touching():
                self.log("Couldn't close the Store again - please take a look.")
                self.emit("needs_you", self.STUCK)

    def save_shot(self, img, kind):
        try:
            os.makedirs(HITS, exist_ok=True)
            cv2.imwrite(os.path.join(HITS, f"{kind}_{datetime.datetime.now():%Y%m%d_%H%M%S}.png"), img)
        except Exception:
            pass

    # ---------------------------------------------------------- once a second
    @staticmethod
    def _floor_score(field):
        """rainbow_ping.score() on an already-cropped mine field."""
        a = np.asarray(field.convert("HSV")).astype(np.int32)
        hh, sat, v = a[..., 0], a[..., 1], a[..., 2]
        m = (sat > 150) & (v > 140)
        frac = np.bincount(hh[m] * rp.HUE_BINS // 256, minlength=rp.HUE_BINS) / m.size
        mass = 100 * (frac.sum() - frac.max())
        return round(float(mass), 2), int((frac > rp.BIN_MIN_FRACTION).sum())

    FLOOR_HIT = 0.35     # rainbow_fp score: rainbow floors score 0.55-1.0, every other floor under 0.1
    FLOOR_HITS = 1       # one reading is enough: the overlay appears within a frame and nothing else matches
    FLOOR_GONE = 0.5     # s of misses in a row (2+ readings) before the floor counts as gone

    DRONE_BTN = (516, 733, 552, 754)   # the mine's drone-pause button (green = pausing on, red = off)

    def drone_button(self, img, L):
        """'green', 'red' or None (not visible / covered) - by the colour of the button's face."""
        x0, y0, x1, y1 = L.box(self.DRONE_BTN)
        patch = img[max(0, y0):y1, max(0, x0):x1]
        if patch.size == 0:
            return None
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        h, sat, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        green = ((h > 40) & (h < 90) & (sat > 100) & (v > 100)).mean()
        red = (((h < 10) | (h > 170)) & (sat > 100) & (v > 80)).mean()
        if green > 0.3 and red < 0.1:
            return "green"
        if red > 0.3 and green < 0.1:
            return "red"
        return None

    def read_drone_button(self, img, L):
        """Two matching readings in a row change the known state; an unreadable one keeps it."""
        st = self.drone_button(img, L)
        if st is None:
            return
        if st != getattr(self, "drone_seen", None):
            self.drone_seen = st
            if getattr(self, "drone_state", None) is not None:
                return                                   # a change needs a second reading

        if st != getattr(self, "drone_state", None):
            was, self.drone_state = getattr(self, "drone_state", None), st
            self.emit("drone_btn", st)
            if was and self.s.get("bomber_on", False) and self.s.get("bomb_by_drones", True):
                self.log("The drone-pause button turned " + st + " - floor bombing "
                         + ("on." if st == "green" else "paused until it's green again."))

    def bomber_active(self):
        """The floor bomber is ticked and - when "only while the drone button is green" is on -
        the game's drone-pause button was last seen green."""
        plan = self.farm.bombing()               # the farming list decides while it's on: never beside an autobomb
        if plan is not None and (plan != "rainbow" or not self.farm.armed):
            return False
        if not (self.s.get("bomber_on", False) or plan == "rainbow"):
            return False
        return not self.s.get("bomb_by_drones", True) or getattr(self, "drone_state", None) == "green"

    def mine_showing(self, img, L):
        """The mine's floor arrows are in view (nothing covers the mine)."""
        sc, _ = chores.find(img, L, "floor_up", self.FLOOR_BTN_AREA)
        return sc >= 0.8

    def floor_field(self, img):
        """The mine field as a PIL picture (for the saved rainbow_*.png), or None."""
        size, now = (img.shape[1], img.shape[0]), time.time()
        cached = getattr(self, "_floor_cv", None)       # finding the game area is slow: reuse it for 10 s
        if cached and cached[0] == size and now - cached[1] < 10:
            rcv = cached[2]
        else:
            rcv = rp.find_canvas(Image.fromarray(img[..., ::-1]))
            self._floor_cv = (size, now, rcv)
        if not rcv:
            return None
        x0, y0, x1, y1 = rp.map_box(rcv, rp.FIELD)
        return Image.fromarray(np.ascontiguousarray(img[y0:y1, x0:x1, ::-1]))

    def floor_check(self, img, L=None):
        """Rainbow floors, by the fixed rainbow-star fingerprint (rainbow_fp - ~2 ms). Fed every frame the
        helper captures (up to ~20 a second), so the bomber starts as soon as a floor appears. A miss
        counts only while the mine is in view (its floor arrows show), so a menu over it isn't a
        cleared floor."""
        if L is None:
            return
        now = time.time()
        self.read_drone_button(img, L)
        score = rainbow_fp.score(img, L)
        hit = score >= self.FLOOR_HIT
        if not hit and not self.mine_showing(img, L):
            return                                      # can't see the mine: no reading
        self.rb_streak = self.rb_streak + 1 if hit else 0
        # Re-arm once the floor has cleared (FLOOR_GONE s of misses), not after a fixed cooldown:
        # floors often follow each other closely, and the next one should be spotted - and bombed -
        # straight away. Each floor still chimes once.
        if hit:
            self.rb_misses, self.rb_miss_since = 0, None
        else:
            self.rb_misses = getattr(self, "rb_misses", 0) + 1
            if getattr(self, "rb_miss_since", None) is None:
                self.rb_miss_since = now
        # Two rainbow floors in a row: the stars stay up from one to the next, so there are no misses
        # (Dec 18: the second one got a follow-up bomb as "still here"). The rocks tell: a finished floor's
        # rocks are all dark for ~0.8 s, then the next floor's are all bright again.
        rocks = rainbow_fp.rocks(img, L)
        if not hit:
            self.rb_mined = False
        elif rocks == "mined":
            self.rb_mined = True
        elif rocks == "fresh" and getattr(self, "rb_mined", False):
            self.rb_mined = False
            self.rb_armed, self.bomb_followups, self.floor_warned = True, 0, False
            self.floor_bombed = False
            self.rb_last_alert = 0                      # its own floor: no waiting out the last one's alert
        # No trace of the stars while the rocks read fine is another floor for sure: two such looks are
        # enough (Dec 18: a plain floor between two rainbow ones was mined out in 0.8 s, so the 0.5 s of
        # misses weren't reached and the second one counted as the first).
        self.rb_plain = getattr(self, "rb_plain", 0) + 1 if not hit and score < 0.05 and rocks else 0
        if not hit and (self.rb_plain >= 2 or self.rb_misses >= 2 and now - self.rb_miss_since >= self.FLOOR_GONE):
            self.rb_armed, self.bomb_followups, self.floor_warned = True, 0, False
            if self.floor_bombed:                       # the floor we bombed is gone
                self.floor_bombed = False
        now = time.time()
        bomber = self.bomber_active()
        if self.rb_streak >= self.FLOOR_HITS and getattr(self, "rb_armed", True) and now - self.rb_last_alert > 1.5:
            self.rb_last_alert, self.rb_armed = now, False
            if bomber:
                self.bomb_pending = now
            if self.s.get("rainbow_ping", True):
                self.emit("rainbow")                    # the chime / notification
            else:
                self.log("Rainbow floor spotted" + (" - bombing it." if bomber else "."))
            path = os.path.join(HITS, f"rainbow_{datetime.datetime.now():%Y%m%d_%H%M%S}.png")

            def save():
                pil = self.floor_field(img)
                if pil is None:
                    return
                os.makedirs(HITS, exist_ok=True)
                pil.save(path)
            threading.Thread(target=save, daemon=True).start()
        elif self.rb_streak >= self.FLOOR_HITS and bomber and not self.bomb_pending and not self.floor_bombed:
            # spotted while the bomber was off (drone button red, or just started): it was never
            # bombed, so it gets the usual bombs now - not a follow-up
            self.floor_bombed = True                    # (set again when the bombs go off)
            self.bomb_pending = now
            self.log("The rainbow floor spotted earlier hasn't been bombed yet - bombing it now.")
        elif self.rb_streak >= self.FLOOR_HITS and bomber and not self.bomb_pending:
            # The same floor is still here after bombing (tough rocks survived): follow up
            wait = float(self.s.get("bomb_followup_s", 12))
            if now - max(self.rb_last_alert, getattr(self, "bomb_last", 0)) < wait:
                return
            fu = self.s.get("bomb_followup", "purple")
            done = getattr(self, "bomb_followups", 0)
            if done < 3:
                self.bomb_followups = done + 1
                if fu in bombs.FLOOR_CHOICES:
                    self.bomb_seq_next = [fu]
                    what = bombs.FLOOR_CHOICES[fu]
                else:
                    self.bomb_seq_next = None              # no follow-up bomb set: repeat the usual ones
                    what = "the usual bombs again"
                self.bomb_pending = now
                self.log(f"Floor bomber: the rainbow floor is still here {wait:.0f} s after bombing - "
                         f"follow-up {done + 1} of 3: {what}.")
            elif not getattr(self, "floor_warned", False):
                self.floor_warned = True
                self.emit("needs_you", "A rainbow floor is still there after the floor bomber's 3 follow-ups "
                                       "- it needs finishing off by hand.")

    GEM_EVERY = 60.0                      # s between gem-count log lines

    def gem_check(self, img, L):
        """About once a minute: read the gem count in the game's top bar. Two reads in a row (a few
        seconds apart) must agree before it's logged, so a momentary misread never is."""
        now = time.time()
        if now < getattr(self, "gem_next", 0):
            return
        g = hud.read_gems(img, L, self.D)
        prev = getattr(self, "gem_cand", None)
        self.gem_cand = g
        if g is None or g != prev:
            self.gem_next = now + 3                  # try again shortly
            return
        self.gem_next, self.gem_cand = now + self.GEM_EVERY, None
        was_held = self.savecheck.held
        msg, stopped = self.savecheck.gems(g, now)
        if stopped:
            self.stop_for_save(msg)
        elif msg:
            self.log(msg)
            if was_held and getattr(self, "run_before_hold", False) and not self.running:
                self.running = True                  # your save is back: carry on as before
                self.emit("running", True)
        self.emit("gems", g, now, self.savecheck.held)

        # (the old "drone toggle should be ..." label check is gone: the drone-pause button's
        # colour now switches the floor bomber - see read_drone_button)


# ============================================================== UI
BG, CARD, FG, MUTED, ACCENT, GOOD, WARN = "#1e1f24", "#2a2c33", "#e8e8ea", "#9a9ca5", "#7cc4ff", "#7ddc8a", "#ffb35c"
WARN_BG = "#5a3a12"                                    # notification bar when there's a warning


class App:
    def __init__(self, root):
        self.root = root
        self.s = load_settings()
        self.engine = Engine(self.s)
        self._build()
        self.phone_jobs = queue.SimpleQueue()            # what the phone asks of the window, done in poll()
        self.engine.phone.window = self.phone_jobs.put
        self.engine.start()
        if not TESTING:
            self.engine.phone.start()
        self.root.after(150, self.poll)
        self.log("Obelisk Helper started. Press Start (or F8) to begin.")
        # Run from the start (it still backs off for a few seconds whenever you click the game).
        # "--paused" starts it paused; test copies ("--no-lock") never start on their own.
        if "--paused" not in sys.argv and "--no-lock" not in sys.argv:
            self.toggle_running()

    # ---------------------------------------------------------- layout
    def _build(self):
        r = self.root
        r.title("Obelisk Helper")
        r.configure(bg=BG)
        r.minsize(640, 760)
        if self.s.get("geometry"):
            try:
                r.geometry(self.s["geometry"])
            except tk.TclError:
                pass
        st = ttk.Style(r)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=FG, fieldbackground=CARD, font=("Segoe UI", 10))
        st.configure("Card.TFrame", background=CARD)
        st.configure("Card.TLabel", background=CARD, foreground=FG)
        st.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=("Segoe UI", 9))
        st.configure("Head.TLabel", background=BG, foreground=FG, font=("Segoe UI Semibold", 11))
        st.configure("Status.TLabel", background=BG, foreground=ACCENT, font=("Segoe UI Semibold", 13))
        st.configure("TCheckbutton", background=CARD, foreground=FG)
        st.map("TCheckbutton", background=[("active", CARD)])
        st.configure("Plain.TCheckbutton", background=BG, foreground=FG)
        st.map("Plain.TCheckbutton", background=[("active", BG)])
        st.configure("Big.TButton", font=("Segoe UI Semibold", 11), padding=(16, 6))
        st.configure("TButton", padding=(10, 4))
        st.configure("TCombobox", fieldbackground=CARD, background=CARD, foreground=FG, arrowcolor=FG)
        st.map("TCombobox", fieldbackground=[("readonly", CARD)], foreground=[("readonly", FG)],
               selectbackground=[("readonly", CARD)], selectforeground=[("readonly", FG)],
               background=[("readonly", CARD)])
        r.option_add("*TCombobox*Listbox.background", CARD)
        r.option_add("*TCombobox*Listbox.foreground", FG)
        r.option_add("*TCombobox*Listbox.selectBackground", "#3a3d47")
        r.option_add("*TCombobox*Listbox.selectForeground", FG)

        outer = ttk.Frame(r, padding=12)
        outer.pack(fill="both", expand=True)

        # --- Kaitlin's button (Dec 28): both of them use this computer
        self.pink_state, self.pink_t = "", 0.0
        self.pink = tk.Button(outer, text=self.PINK_TEXT, command=self.pink_clicked, bg=waiting.PINK, fg=waiting.INK, relief="flat",
                              activebackground=waiting.PINKER, activeforeground=waiting.INK, disabledforeground=waiting.INK, cursor="hand2",
                              font=("Segoe UI Semibold", 15), pady=12, wraplength=560)
        self.pink.pack(fill="x", pady=(0, 12))
        self.pink.bind("<Configure>", lambda e: self.pink.configure(wraplength=max(200, e.width - 30)))

        # --- top: status + controls
        top = ttk.Frame(outer)
        top.pack(fill="x")
        self.start_btn = ttk.Button(top, text="▶  Start", style="Big.TButton", command=self.toggle_running)
        self.start_btn.pack(side="left")
        self.status = ttk.Label(top, text="Starting…", style="Status.TLabel")
        self.status.pack(side="left", padx=14)
        ttk.Label(top, text="F8 = start/pause", foreground=MUTED, background=BG).pack(side="right")

        # --- bottom (every tab): notification bar + log. Packed first so it always stays visible.
        st.configure("Alert.TButton", background="#b3343f", foreground="white")
        st.map("Alert.TButton", background=[("active", "#cf4450")])
        bottom = ttk.Frame(outer)
        bottom.pack(side="bottom", fill="x", pady=(10, 0))
        self.notice = tk.Frame(bottom, bg=CARD)
        self.notice.pack(fill="x")
        # buttons are packed first so a long warning can never squeeze them
        self.dismiss_btn = ttk.Button(self.notice, text="Dismiss", command=self.dismiss_warnings)
        self.dismiss_btn.pack(side="right", padx=(4, 8), pady=4)
        self.notice_lbl = tk.Label(self.notice, text="No warnings", bg=CARD, fg=MUTED, anchor="w", justify="left",
                                   font=("Segoe UI Semibold", 10), padx=10, pady=6, wraplength=440)
        self.notice_lbl.pack(side="left", fill="x", expand=True)
        self.wrap_to(self.notice, self.notice_lbl, 200, 420)
        self.chime_lbl = ttk.Label(bottom, text="", foreground=ACCENT, background=BG, font=("Segoe UI", 9))
        self.chime_lbl.pack(anchor="w", pady=(2, 0))
        lf = ttk.Frame(bottom, style="Card.TFrame")
        lf.pack(fill="x", pady=(4, 0))
        self.logbox = tk.Text(lf, height=4, bg=CARD, fg=FG, insertbackground=FG, relief="flat",
                              font=("Consolas", 9), wrap="word", state="disabled", padx=8, pady=6)
        sb = ttk.Scrollbar(lf, command=self.logbox.yview)
        self.logbox.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.logbox.pack(side="left", fill="both", expand=True)
        self.log_picker = logview.Picker()
        self.logbox.tag_configure("good", foreground=GOOD)
        self.logbox.tag_configure("warn", foreground=WARN)
        self.logbox.tag_configure("chime", foreground=ACCENT)
        self.warnings = collections.OrderedDict()     # kind -> text

        st.configure("TNotebook", background=BG, borderwidth=0)
        st.configure("TNotebook.Tab", background=BG, foreground=MUTED, padding=(14, 5), font=("Segoe UI Semibold", 10))
        st.map("TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", FG)])
        nb = ttk.Notebook(outer)
        nb.pack(fill="both", expand=True, pady=(10, 0))
        self.nb = nb
        self.farmtab = farmtab.FarmTab(self, nb, (CARD, FG, MUTED, WARN))
        self.todotab = todotab.TodoTab(self, nb, (CARD, FG, MUTED, WARN))
        ctl = ttk.Frame(nb, padding=(0, 8))
        nb.add(ctl, text="Controls")
        if not self.s.get("controls_tidied"):            # Dec 24: other sections than before - the alerts start folded
            self.s["collapsed"] = [k for k in self.s.get("collapsed", []) if k in ("stars", "bomber", "away")] + ["alerts"]
            self.s["controls_tidied"] = True

        def card(title, key, **k):
            head = self.section(ctl, title, key, **k)
            f = ttk.Frame(ctl, style="Card.TFrame", padding=(10, 8))
            f.pack(fill="x")
            self.fold(head, f)
            return f

        def row(parent, first=False):
            f = ttk.Frame(parent, style="Card.TFrame")
            f.pack(fill="x", pady=(0 if first else 5, 0))
            return f

        def tick(parent, text, var, cmd, **k):
            ttk.Checkbutton(parent, text=text, variable=var, command=cmd).pack(side="left", **k)

        def words(parent, text, **k):
            ttk.Label(parent, text=text, style="Card.TLabel").pack(side="left", **k)

        def number(parent, var, lo, hi, cmd, step=1):
            w = ttk.Spinbox(parent, from_=lo, to=hi, increment=step, width=5, textvariable=var, command=cmd)
            w.pack(side="left", padx=6)
            w.bind("<FocusOut>", lambda e: cmd())
            w.bind("<Return>", lambda e: cmd())

        def small(parent, text=""):
            w = tk.Label(parent, text=text, bg=CARD, fg=MUTED, font=("Segoe UI", 9), justify="left", anchor="w")
            w.pack(fill="x", pady=(6, 0))
            self.wrap_to(parent, w, 300, 30)
            return w

        # --- general
        f = card("General", "general", pady=(4, 4))
        self.v_keep = tk.BooleanVar(value=self.s.get("keep_game_open", False))
        self.v_ret = tk.BooleanVar(value=self.s.get("idle_return_on", True))
        self.v_obs = tk.BooleanVar(value=self.s.get("obs_autostart", True))
        tick(row(f, True), "Keep the game open: start it again if it's been closed for 2 minutes", self.v_keep, self.chores_changed)
        tick(row(f), "Close a menu left open", self.v_ret, self.chores_changed)
        tick(row(f), "Start OBS's replay buffer with the helper (F9 saves both replays)", self.v_obs, self.opts_changed)
        small(f, f"While the game is the window in front, the helper waits: only stars get tapped. It carries on once you click elsewhere, "
                 f"or after {ec.LEFT_ALONE / 60:.0f} idle minutes.")

        # --- shooting stars (base mining screen)
        f = row(card("Shooting stars", "stars"), True)
        self.v_stars = tk.BooleanVar(value=self.s.get("stars_on", False))
        tick(f, "Tap shooting stars", self.v_stars, self.opts_changed)
        self.stars_lbl = ttk.Label(f, text="", style="Muted.TLabel")
        self.stars_lbl.pack(side="left", padx=(18, 0))

        # --- rainbow bombing
        c = card("Rainbow bombing", "bomber")
        f = row(c, True)
        self.v_bomber = tk.BooleanVar(value=self.s.get("bomber_on", False))
        tick(f, "Bomb rainbow floors with:", self.v_bomber, self.bomber_changed)
        # Transmuter, then Plenty, then Infinity Bombs x N - kept in settings as the ordered bomb_seq
        seq = self.s.get("bomb_seq", ["transmuter", "plenty"])
        self.v_b_trans = tk.BooleanVar(value="transmuter" in seq)
        self.v_b_plenty = tk.BooleanVar(value="plenty" in seq)
        self.v_b_inf = tk.BooleanVar(value="purple" in seq)
        self.v_b_inf_n = tk.StringVar(value=str(max(1, seq.count("purple") or int(self.s.get("bomb_inf_n", 1)))))
        for text, var in (("Transmuter Bomb", self.v_b_trans), ("Bomb of Plenty", self.v_b_plenty),
                          ("Infinity Bomb  x", self.v_b_inf)):
            tick(f, text, var, self.bomber_changed, padx=(10, 0))
        number(f, self.v_b_inf_n, 1, 20, self.bomber_changed)
        f = row(c)
        words(f, "If the floor is still there after")
        self.v_fu_s = tk.StringVar(value=str(int(float(self.s.get("bomb_followup_s", 12)))))
        number(f, self.v_fu_s, 5, 60, self.bomber_changed)
        words(f, "s, use")
        fu = self.s.get("bomb_followup", "purple")
        self.v_fu = tk.StringVar(value=bombs.FLOOR_CHOICES.get(fu, "(the same bombs)"))
        cb = ttk.Combobox(f, textvariable=self.v_fu, state="readonly", width=16,
                          values=["(the same bombs)"] + list(bombs.FLOOR_CHOICES.values()))
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self.bomber_changed())
        ttk.Label(f, text="(up to 3 times)", style="Muted.TLabel").pack(side="left")
        f = row(c)
        self.v_bdrone = tk.BooleanVar(value=self.s.get("bomb_by_drones", True))
        tick(f, "Only while the game's drone-pause button is green", self.v_bdrone, self.bomber_changed)
        self.toggle_lbl = ttk.Label(f, text="", style="Muted.TLabel")
        self.toggle_lbl.pack(side="left", padx=(12, 0))
        small(c, "While the farming list is on, its task decides whether rainbow floors get bombed. The bombs chosen here are used.")

        # --- chores done while you're not in the game
        c = card("Chores", "away")
        f = row(c, True)
        self.v_bug = tk.BooleanVar(value=self.s.get("lootbug_on", True))
        self.v_bugbuy = tk.BooleanVar(value=self.s.get("lootbug_buy", True))
        tick(f, "Loot lootbugs", self.v_bug, self.chores_changed)
        tick(f, "and Buy All of Game Speed 2x and Bomb Recharge 10x (nothing else)", self.v_bugbuy, self.chores_changed, padx=(12, 0))
        f = row(c)
        self.v_free = tk.BooleanVar(value=self.s.get("freebie_on", True))
        self.v_every = tk.StringVar(value=str(self.s.get("freebie_every_min", 50)))
        tick(f, "Claim the Store's Freebie Pack every", self.v_free, self.chores_changed)
        number(f, self.v_every, 10, 600, self.chores_changed, 5)
        words(f, "minutes")
        ttk.Button(f, text="Claim now", command=self.claim_now).pack(side="right")
        f = row(c)
        self.v_barr = tk.BooleanVar(value=self.s.get("barrage_on", False))
        self.v_barr_every = tk.StringVar(value=str(self.s.get("barrage_every_min", 10)))
        tick(f, "Fire all Infinity, D20, Battery, Cherry and Gem Bombs every", self.v_barr, self.chores_changed)
        number(f, self.v_barr_every, 1, 600, self.chores_changed)
        words(f, "minutes")
        ttk.Button(f, text="Fire now", command=self.barrage_now).pack(side="right")
        self.v_gifts = tk.BooleanVar(value=self.s.get("gifts_on", True))
        tick(row(c), "Collect the Christmas event's gift boxes (waits on its fight screen when there's nothing else to do)",
             self.v_gifts, self.chores_changed)
        self.v_stats = tk.BooleanVar(value=self.s.get("stats_export_on", True))
        f = row(c)
        tick(f, "Export the game's stats to a text file about three times a day", self.v_stats, self.chores_changed)
        ttk.Button(f, text="Open folder", command=self.open_exports).pack(side="right")
        self.chore_lbl = small(c)
        self.chore_info()

        # --- alerts: Windows notifications (each kind off until you switch it on), and the rainbow floor's sound
        c = card("Alerts", "alerts")
        self.v_notify = {}
        for i, (kind, label) in enumerate(notify.KINDS):
            f = row(c, i == 0)
            v = tk.BooleanVar(value=notify.enabled(self.s, kind))
            tick(f, "Windows notification: " + label, v, self.notify_changed)
            self.v_notify[kind] = v
            if i == 0:
                ttk.Button(f, text="Send a test", command=lambda: notify.send(
                    "Obelisk Helper", "Test notification - this is how they'll look.")).pack(side="right")
        self.v_ping = tk.BooleanVar(value=self.s.get("rainbow_ping", True))
        self.v_chime = {}
        for key, label, _ in CHIMES:
            f = row(c)
            tick(f, f"Sound: {label}", self.v_ping, self.opts_changed)
            v = tk.StringVar(value=self.chime_sound(key))
            cb = ttk.Combobox(f, textvariable=v, values=list(SOUNDS), state="readonly", width=21)
            cb.pack(side="left", padx=8)
            cb.bind("<<ComboboxSelected>>", lambda e, k=key: self.chimes_changed(k))
            ttk.Button(f, text="▶", width=2, command=lambda v=v: play_sound(v.get())).pack(side="left")
            self.v_chime[key] = v
        self.refresh_notice()

        r.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---------------------------------------------------------- collapsible sections
    def section(self, parent, title, key, pady=(14, 4)):
        """A section heading with a ▼/▶ arrow; clicking it folds the card given to fold()."""
        h = ttk.Frame(parent)
        h.pack(fill="x", pady=pady)
        arrow = ttk.Label(h, text="▼", style="Head.TLabel", width=3, cursor="hand2", font=("Segoe UI", 10))
        arrow.pack(side="left")
        lab = ttk.Label(h, text=title, style="Head.TLabel", cursor="hand2")
        lab.pack(side="left")
        h._fold = (key, arrow, (arrow, lab))
        return h

    def fold(self, head, card):
        key, arrow, clickable = head._fold

        def apply():
            if key in self.s.get("collapsed", []):
                card.pack_forget()
                arrow.configure(text="▶")
            else:
                card.pack(fill="x", after=head)
                arrow.configure(text="▼")

        def toggle(e=None):
            folded = list(self.s.get("collapsed", []))
            if key in folded:
                folded.remove(key)
            else:
                folded.append(key)
            self.s["collapsed"] = folded
            if not TESTING:
                save_settings(self.s)
            apply()
        for w in clickable:
            w.bind("<Button-1>", toggle)
        apply()

    def wrap_to(self, frame, label, least, pad):
        """Keep a label's text wrapped to its frame's width (frame width - pad, at least `least`).
        Loop-proof: re-wrapping changes the label's size, which can resize the frame and fire this
        again - inside Tk's layout pass that never ended (the helper hung on opening the Controls
        tab). Small changes are ignored, and after 8 changes within 2 s it stops for a moment."""
        st = {"n": 0, "t": 0.0}

        def on(e):
            want = max(least, e.width - pad)
            try:
                cur = int(float(label.cget("wraplength") or 0))
            except (ValueError, tk.TclError):
                cur = 0
            if abs(want - cur) < 12:
                return
            now = time.time()
            if now - st["t"] > 2:
                st["n"], st["t"] = 0, now
            st["n"] += 1
            if st["n"] > 8:
                return
            label.configure(wraplength=want)
        frame.bind("<Configure>", on, add="+")

    def notify(self, kind, title, body=""):
        """A Windows notification, if that kind is switched on (Controls tab). Repeats of the same
        message are held back for 10 minutes (Deep-Sea arrivals: 5)."""
        if TESTING or not notify.enabled(self.s, kind):
            return
        last = self.__dict__.setdefault("_notified", {})
        now = time.time()
        if now - last.get((kind, body), 0) < (300 if kind == "deep_sea" else 600):
            return
        last[(kind, body)] = now
        notify.send(title, body)

    def on_gems(self, g, t, wrong_save=False):
        """Gem count (the game's top bar), about once a minute: in the log and data/gems.csv
        (not while the game looks like it's on a different save - see savecheck.py)."""
        old = getattr(self, "gems_last", None)
        self.gems_last = g
        ch = "" if old is None or old == g else f" ({g - old:+,})"
        self.log(f"Gems: {g:,}{ch}")
        if not wrong_save:
            self.engine.phone.gems(g, t)
        if "--no-lock" not in sys.argv and not wrong_save:
            tracker._append(GEMS_CSV, ["time", "gems"], {"time": tracker._ts(t), "gems": g})

    # ---------------------------------------------------------- chimes + warnings
    def chime_sound(self, key):
        default = next((d for k, _, d in CHIMES if k == key), "Fanfare")
        name = self.s.get("chimes", {}).get(key, default)
        return name if name in SOUNDS else default

    def chimes_changed(self, key):
        self.s.setdefault("chimes", {})[key] = self.v_chime[key].get()
        save_settings(self.s)
        play_sound(self.v_chime[key].get())

    def chime(self, key, reason):
        """Every chime goes through here, so the log always says why it played. The sound is
        the one picked for this trigger on the Controls tab."""
        silent_floor = key == "floors" and self.chime_sound(key) == "Off"      # floors only if you heard one
        self.log(f"♪ Chime - {reason}", "chime", show=not silent_floor)
        self.chime_lbl.configure(text=f"Last chime ({datetime.datetime.now():%H:%M:%S}): {reason}")
        play_sound(self.chime_sound(key))
        flash(self.engine.ptr.top)

    def warn(self, kind, text, log=True):
        if log and self.warnings.get(kind) != text:
            self.log("⚠ " + text, "warn")
        self.warnings[kind] = text
        self.refresh_notice()

    def dismiss_warnings(self):
        if self.warnings:
            self.log("Warnings dismissed.")
        self.warnings.clear()
        self.refresh_notice()

    def refresh_notice(self):
        self.engine.phone.warnings = list(self.warnings.values())
        if self.warnings:
            txt = "\n".join("⚠ " + t for t in self.warnings.values())
            self.notice.configure(bg=WARN_BG)
            self.notice_lbl.configure(text=txt, bg=WARN_BG, fg="#ffd9a8")
            self.dismiss_btn.state(["!disabled"])
        else:
            self.notice.configure(bg=CARD)
            self.notice_lbl.configure(text="No warnings", bg=CARD, fg=MUTED)
            self.dismiss_btn.state(["disabled"])
    # ---------------------------------------------------------- controls
    def toggle_running(self):
        self.engine.set_running(not self.engine.running)
        self.update_running(self.engine.running)

    def update_running(self, on):
        self.start_btn.configure(text="⏸  Pause" if on else "▶  Start")
        self.log("Helper started." if on else "Helper paused.")

    def opts_changed(self):
        self.s["stars_on"] = self.v_stars.get()
        self.s["obs_autostart"] = self.v_obs.get()
        self.s["rainbow_ping"] = self.v_ping.get()
        save_settings(self.s)

    def bomber_changed(self):
        self.s["bomber_on"] = self.v_bomber.get()
        self.s["bomb_by_drones"] = self.v_bdrone.get()
        by_name = {n: k for k, n in bombs.FLOOR_CHOICES.items()}
        try:
            n_inf = max(1, min(20, int(float(self.v_b_inf_n.get()))))
        except ValueError:
            n_inf = int(self.s.get("bomb_inf_n", 1))
        self.v_b_inf_n.set(str(n_inf))
        self.s["bomb_inf_n"] = n_inf
        self.s["bomb_seq"] = (["transmuter"] * self.v_b_trans.get() + ["plenty"] * self.v_b_plenty.get()
                              + ["purple"] * (n_inf if self.v_b_inf.get() else 0))
        self.s["bomb_followup"] = by_name.get(self.v_fu.get(), "")
        try:
            self.s["bomb_followup_s"] = max(5.0, min(60.0, float(self.v_fu_s.get())))
        except ValueError:
            self.v_fu_s.set(str(int(self.s.get("bomb_followup_s", 12))))
        save_settings(self.s)

    def open_exports(self):
        where = self.engine.stats.where
        if os.path.isdir(where):
            os.startfile(where)
        else:
            self.log("Nothing has been exported yet.")

    def chores_changed(self):
        self.s["idle_return_on"] = self.v_ret.get()
        self.s["lootbug_on"] = self.v_bug.get()
        self.s["lootbug_buy"] = self.v_bugbuy.get()
        self.s["freebie_on"] = self.v_free.get()
        self.s["gifts_on"] = self.v_gifts.get()
        self.s["stats_export_on"] = self.v_stats.get()
        self.s["keep_game_open"] = self.v_keep.get()
        was = self.s.get("barrage_on", False)
        self.s["barrage_on"] = self.v_barr.get()
        for var, key, lo, hi in [(self.v_every, "freebie_every_min", 10, 600),
                                 (self.v_barr_every, "barrage_every_min", 1, 600)]:
            try:
                self.s[key] = max(lo, min(hi, int(float(var.get()))))
            except ValueError:
                var.set(str(self.s.get(key)))
        if self.s["barrage_on"] and not was:           # just switched on: first round once you're not in the game
            self.engine.next_barrage = time.time()
        save_settings(self.s)
        self.chore_info()

    def barrage_now(self):
        if self.engine.dry_run or TESTING:
            self.log("Fire now: not in a test copy (no clicks).")
            return
        self.engine.next_barrage = 0
        self.engine.barrage_force = True
        self.log("Firing all the bombs now (as soon as you're not in the game)…")

    def notify_changed(self):
        self.s["notify"] = {k: v.get() for k, v in self.v_notify.items()}
        save_settings(self.s)

    def claim_now(self):
        if self.engine.dry_run or TESTING:
            self.log("Claim now: not in a test copy (no clicks).")
            return
        self.engine.next_freebie = 0
        self.engine.freebie_force = True
        self.log("Claiming the Store's Freebie now (as soon as you're not in the game)…")

    def chore_info(self):
        if not hasattr(self, "chore_lbl"):
            return
        parts = []
        nf = self.engine.next_freebie
        if self.engine.worklock.paused(time.time()):
            parts.append(f"Freebies paused by the work-hours lock until {worklock.when(self.engine.worklock.until)} "
                         f"({self.engine.worklock.why})")
        elif self.s.get("freebie_on", True):
            parts.append(f"Next freebie: {datetime.datetime.fromtimestamp(nf):%H:%M}")
        if self.s.get("barrage_on", False):
            parts.append(f"Next bombs: {datetime.datetime.fromtimestamp(self.engine.next_barrage):%H:%M}")
        if getattr(self, "freebie_last", None):
            parts.append(f"last claimed {datetime.datetime.fromtimestamp(self.freebie_last):%H:%M}")
        if getattr(self, "bugs_looted", 0):
            parts.append(f"lootbugs looted: {self.bugs_looted}")
        self.chore_lbl.configure(text="   ·   ".join(parts))

    # ---------------------------------------------------------- events from the engine
    def poll(self):
        """Handle everything the engine sent. One failing event must never stop the window
        from updating, so each is handled on its own and errors go to errors.log."""
        now = time.time()
        # Dec 22: "Claim now" from outside the window (remote check-ins): a file named claim_now.flag
        # in the helper's folder does what the Controls tab's button does, then is removed.
        if now - getattr(self, "_flag_t", 0) > 2:
            self._flag_t = now
            flag = os.path.join(HERE, "claim_now.flag")
            if os.path.exists(flag):
                try:
                    os.remove(flag)
                    self.claim_now()
                except Exception:
                    pass
            flag = os.path.join(HERE, "upload_now.flag")         # the same for a cloud save
            if os.path.exists(flag):
                try:
                    os.remove(flag)
                    self.engine.upload_ask = True
                except OSError:
                    pass
        while not self.phone_jobs.empty():
            try:
                self.phone_jobs.get()(self)
            except Exception as e:
                self.report_error("doing what the phone asked", e)
        gap = now - getattr(self, "_last_poll", now)
        if gap > 10:
            self.log(f"Note: this window didn't update for {gap:.0f} s (catching up now).", "warn")
        self._last_poll = now
        try:
            for _ in range(500):                       # bounded, so the window stays responsive
                try:
                    ev = self.engine.events.get_nowait()
                except queue.Empty:
                    break
                try:
                    self.handle_event(ev)
                except Exception as e:
                    self.report_error(f"handling {ev[0]}", e)
        finally:
            self.root.after(150, self.poll)

    def report_error(self, what, e):
        import traceback
        try:
            if not TESTING:
                with open(os.path.join(HERE, "errors.log"), "a", encoding="utf-8") as f:
                    f.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] while {what}\n"
                            f"{traceback.format_exc()}\n")
        except Exception:
            pass
        self.log(f"Internal error while {what}: {e!r} (details in errors.log)", "warn")

    def handle_event(self, ev):
        kind = ev[0]
        if kind == "status":
            self.status.configure(text=ev[1])
        elif kind == "log":
            self.log(ev[1])
        elif kind == "running":
            self.update_running(ev[1])
        elif kind == "gems":
            self.on_gems(ev[1], ev[2], ev[3] if len(ev) > 3 else False)
        elif kind == "leaving":
            self.pink.configure(text=ev[1])
        elif kind == "left":
            self.left(*ev[1:])
        elif kind == "rainbow":
            self.chime("floors", "Rainbow floor spotted!")
            self.notify("floors", "Rainbow floor spotted!", "A rainbow-type floor is showing in the mine.")
        elif kind == "deep_sea":
            if ev[1]:
                self.log("The mine reached the Deep-Sea zone.", "good")
                self.notify("deep_sea", "Deep-Sea zone reached!", "The mine just got to the Deep-Sea zone.")
            else:
                self.log("The mine is already in the Deep-Sea zone - the notification comes the next time it "
                         "gets there from another zone.")
        elif kind == "drone_btn":
            self.toggle_lbl.configure(text=f"(it's {ev[1]} now)")
        elif kind == "needs_you":
            self.warn("needs_you", ev[1])
            self.notify("needs_you", "Obelisk Helper needs you", ev[1])
        elif kind == "star":
            self.stars_lbl.configure(text=f"{ev[1]} caught since the helper started")
        elif kind == "lootbug":
            self.bugs_looted = getattr(self, "bugs_looted", 0) + 1
            self.chore_info()
        elif kind == "freebie_claimed":
            self.freebie_last = ev[1]
            self.chore_info()
        elif kind in ("freebie_next", "barrage_next"):
            self.chore_info()

    def log(self, msg, tag=None, show=True):
        """Everything goes to obelisk_helper.log; the window's small log only shows the lines that
        logview picks (gem changes, chimes, problems)."""
        line = f"[{datetime.datetime.now():%H:%M:%S}] {msg}\n"
        self.engine.phone.line(msg)
        if show and self.log_picker.shows(msg, tag, time.time()):
            self.logbox.configure(state="normal")
            self.logbox.insert("end", line, tag or ())
            if int(self.logbox.index("end-1c").split(".")[0]) > 500:
                self.logbox.delete("1.0", "100.0")
            self.logbox.see("end")
            self.logbox.configure(state="disabled")
        try:
            if TESTING:
                raise OSError("test copy")
            with open(LOGFILE, "a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass

    # ---------------------------------------------------------- Kaitlin's button
    PINK_TEXT = "Kaitlin has permission to click this button to close the game and the helper"

    def pink_clicked(self):
        now = time.time()
        if self.pink_state == "":
            self.pink_state, self.pink_t = "sure?", now
            self.pink.configure(text="Click again to confirm", bg=waiting.PINKER)
            self.root.after(10000, lambda: self.pink_back(now))
        elif self.pink_state == "sure?" and now - self.pink_t > 0.5:      # (a double-click isn't a yes)
            if TESTING:
                return self.pink_back(self.pink_t)
            self.pink_state = "leaving"
            self.pink.configure(text="Closing…", state="disabled")
            self.log("Kaitlin's button: closing the game and the helper.")
            self.engine.leaving = "asked"
            self.root.after(75000, lambda: self.left("late", None, False))        # if the helper's own thread hangs

    def pink_back(self, t):
        if self.pink_state == "sure?" and self.pink_t == t:
            self.pink_state = ""
            self.pink.configure(text=self.PINK_TEXT, bg=waiting.PINK)

    def left(self, save, auto, gone):
        """The game is closed (or won't): leave the waiting program behind and go."""
        if self.pink_state != "leaving":
            return
        self.pink_state = "left"
        if not gone:
            self.log("Kaitlin's button: the game's window didn't close.")
        try:
            with open(waiting.STATE, "w", encoding="utf-8") as f:
                json.dump({"t": time.time(), "save": save, "auto": auto, "gone": gone}, f)
            self.start_waiting()
        except OSError as e:
            self.log(f"Couldn't start the waiting program: {e!r}")
        self.on_close()

    @staticmethod
    def start_waiting():
        subprocess.Popen([sys.executable, os.path.join(HERE, "waiting.py")], cwd=HERE, close_fds=True,
                         creationflags=0x00000008 | 0x00000200)               # on its own: it outlives the helper

    def on_close(self):
        self.engine.stop_flag = True
        self.engine.ptr.release()
        self.engine.gift_row(time.time(), 0)
        self.engine.phone.stop()
        self.s["geometry"] = self.root.geometry()
        save_settings(self.s)
        self.root.after(200, self.root.destroy)


ICON = os.path.join(HERE, "icon", "obelisk_helper.ico")


def set_icon(root):
    """The helper's own icon on the window (main() also sets the taskbar app ID)."""
    if os.path.exists(ICON):
        try:
            root.iconbitmap(default=ICON)       # default=: dialogs and pop-up windows get it too
        except tk.TclError:
            pass


def start_crash_watch(app):
    """The window has frozen ("not responding") without leaving any clue, because pythonw has nowhere
    to print. This records what every thread was doing when it happens:
    - the window hasn't updated for 10 s (and again at 60 s): Python and native (Windows/Tk-level)
      stacks of every thread to errors.log - early, so there's a record even if the window gets closed;
    - something holds Python itself stuck for 2 min, or a hard crash: faulthandler to crash_trace.log."""
    import faulthandler, traceback
    try:
        app._crash_f = open(os.path.join(HERE, "crash_trace.log"), "a", encoding="utf-8")
        faulthandler.enable(file=app._crash_f, all_threads=True)
    except Exception:
        app._crash_f = None

    try:   # looked up now: Tk calls from the watch thread would wait on the frozen window thread
        helper_hwnd = u.GetAncestor(app.root.winfo_id(), 2)
    except Exception:
        helper_hwnd = 0

    def dump(why):
        names = {t.ident: t.name for t in threading.enumerate()}
        out = [f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {why} What each thread was doing:\n"]
        for tid, fr in sys._current_frames().items():
            out.append(f"--- thread {names.get(tid, tid)}\n" + "".join(traceback.format_stack(fr)))
        try:   # where a thread is stuck below Python (a Windows or Tk call): see hangdump.py
            import hangdump
            out.append(hangdump.native_stacks({t.native_id: t.name for t in threading.enumerate()}) + "\n")
        except Exception as e:
            out.append(f"(native stacks unavailable: {e})\n")
        try:
            top = app.engine.ptr.top
            out.append(f"game window hung: {bool(top and u.IsHungAppWindow(top))}; "
                       f"helper window hung: {bool(u.IsHungAppWindow(helper_hwnd))}\n")
        except Exception:
            pass
        with open(os.path.join(HERE, "errors.log"), "a", encoding="utf-8") as f:
            f.write("".join(out) + "\n")

    def watch():
        last_tick, stall, dumps = time.time(), None, 0
        while True:
            if app._crash_f:   # fires only if this thread itself can't run for 2 min
                faulthandler.dump_traceback_later(120, file=app._crash_f)
            time.sleep(2)
            now = time.time()
            slept = now - last_tick > 20            # the PC was asleep: not a freeze
            last_tick = now
            lp = getattr(app, "_last_poll", now)
            gap = now - lp
            if slept or gap < 10:
                continue
            if stall != lp:
                stall, dumps = lp, 0
            if (dumps == 0 and gap >= 10) or (dumps == 1 and gap >= 60):
                dumps += 1
                try:
                    dump(f"The window hasn't updated for {gap:.0f} s.")
                except Exception:
                    pass

    def thread_error(a):
        try:
            with open(os.path.join(HERE, "errors.log"), "a", encoding="utf-8") as f:
                f.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] uncaught error in thread "
                        f"{a.thread.name if a.thread else '?'}\n"
                        + "".join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)) + "\n")
        except Exception:
            pass
    threading.excepthook = thread_error
    threading.Thread(target=watch, daemon=True, name="hang-watch").start()


def main():
    u.SetProcessDPIAware()
    # the window and the worker share Python's lock: hand it over every 1 ms instead of 5, so a
    # burst of Tk calls in the window can't hold the worker up for seconds (and vice versa)
    sys.setswitchinterval(0.001)
    try:   # own taskbar identity, so the button shows the helper's icon rather than Python's
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ObeliskHelper.App")
    except Exception:
        pass
    if "--no-lock" not in sys.argv and waiting.instead(time.time()):      # started with Windows, but it's to stay closed for now
        App.start_waiting()
        return
    k32.CreateMutexW.restype = wt.HANDLE
    global _mutex
    _mutex = k32.CreateMutexW(None, False, "Local\\ObeliskHelperApp")
    testing = "--no-lock" in sys.argv          # developer test copy: watch only, never clicks
    if k32.GetLastError() == 183 and not testing:
        messagebox.showinfo("Obelisk Helper", "Obelisk Helper is already running.")
        return
    for _ in range(50):                        # the waiting program sees this one within a second and ends
        if testing or not waiting.running(waiting.WAITING):
            break
        time.sleep(0.1)
    # Block the old standalone scripts while the app runs (they'd fight over the game)
    others = []
    for name, label in [("Local\\RainbowPingIdleObeliskMiner", "Rainbow Ping")]:
        h = k32.CreateMutexW(None, False, name)
        if k32.GetLastError() == 183:
            others.append(label)
        globals().setdefault("_held", []).append(h)
    root = tk.Tk()
    set_icon(root)
    if others and not testing:
        messagebox.showwarning("Obelisk Helper", "Please close the old " + " and ".join(others) +
                               " window(s) first - this app replaces them.")
        root.destroy()
        return
    app = App(root)
    if not testing:
        start_crash_watch(app)
    root.mainloop()


if __name__ == "__main__":
    main()
