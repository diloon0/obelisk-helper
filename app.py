"""Obelisk Helper - one window for the Idle Obelisk Miner helpers.

 * Event Collector: clicks snowflakes and mines ore nodes in the seasonal event
   (clicks go straight to the game window; your mouse is never moved).
 * Resource tracker: reads the event's resource bar, shows counts, gains and
   rates, and plays a chime when a resource reaches a milestone you set.
 * Rainbow Ping: pings on rainbow floors and warns if the drone pause toggle
   isn't on the setting you chose.

Keep the game window maximized (the number reader is tuned for that size).
"""
import ctypes, ctypes.wintypes as wt, math, os, sys, json, time, threading, queue, collections, datetime, winsound
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox
import numpy as np
import cv2
from PIL import Image, ImageTk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import event_collector as ec      # noqa: E402
import rainbow_ping as rp         # noqa: E402
import rainbow_fp                 # noqa: E402
import wgc                        # noqa: E402
import replay
import obsws                      # noqa: E402
import resource_bar as rb         # noqa: E402
import hud                        # noqa: E402
import enemies                    # noqa: E402
import tracker                    # noqa: E402
import stats                      # noqa: E402
import enemy_stats                # noqa: E402
import planner                    # noqa: E402
import pets                       # noqa: E402
import snowtab                    # noqa: E402
import runtime                    # noqa: E402
import chores                     # noqa: E402
import bombs                      # noqa: E402
import notify                     # noqa: E402
import zones                      # noqa: E402
import logview                    # noqa: E402
import refinery                   # noqa: E402
import keepgame                   # noqa: E402
import savecheck                  # noqa: E402
import worklock                   # noqa: E402
import stars                      # noqa: E402
PET_KEYS = [f"{p['name']} Lv" for p in pets.PETS]
BUILD_KEYS = stats.STATS + PET_KEYS
TESTING = "--no-lock" in sys.argv     # developer test copy: never clicks, never writes your files
tracker.WRITE = not TESTING

SETTINGS = os.path.join(HERE, "settings.json")
LOGFILE = os.path.join(HERE, "obelisk_helper.log")
MARKS_CSV = os.path.join(HERE, "data", "marks.csv")
GEMS_CSV = os.path.join(HERE, "data", "gems.csv")             # your gem count about once a minute
RESOURCES_CSV = os.path.join(HERE, "data", "resources.csv")   # resource totals every 30 s (coins per hour)
HITS = os.path.join(HERE, "hits")
AUTO_REPLAYS_CSV = os.path.join(HERE, "data", "auto_replays.csv")   # OBS replays saved after Snow King waves
STAR_BADGES = os.path.join(HERE, "data", "star_badges")      # each star's badge symbol, learned on arrival
u, k32 = ctypes.windll.user32, ctypes.windll.kernel32

DEFAULT_NAMES = {"gems": "Gems", "snowflakes": "Snowflakes", "baubles": "Baubles", "socks": "Socks",
                 "gingerbread": "Gingerbread", "bells": "Bells", "candy": "Candy", "marshmallow": "Marshmallow",
                 "sled": "Sled", "broom": "Broom", "ice": "Ice",
                 "holly": "Holly", "holly_bar": "Holly Bar"}
FLOOR_STEPS = [("off", "stay on this floor"), ("up", "move up a floor"), ("down", "move down a floor")]
TOGGLE_MODES = [("rainbow", "Rainbow Floors"), ("g_rainbow", "G. Rainbow Floors"),
                ("golden", "Golden Floors"), ("none", "Don't check")]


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
CHIMES = [("floors", "Rainbow / golden floor", "Three ascending trills"),
          ("toggle", "Drone toggle wrong", "Falling warning"),
          ("wave_alert", "Wave alert reached", "Fanfare"),
          ("best_wave", "New best wave", "Off"),
          ("milestone", "Resource milestone", "Fanfare"),
          ("snow_afford", "Snowflake upgrade affordable", "Fanfare"),
          ("pet", "Pet levelled up", "Fanfare")]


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
    s = {"names": {}, "milestones": {}, "toggle_mode": "rainbow", "rainbow_ping": True,
         "collect_flakes": True, "collect_ores": True, "geometry": "",
         "snow_levels": [0, 0, 0, 0, 0, 0, 0], "snow_catch": 1.0, "afford_alert": True}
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
class Engine(threading.Thread):
    """Captures the game ~15x/s, runs the collector, and once a second reads the
    resource bar and checks for rainbow floors. Talks to the UI through `events`."""

    def __init__(self, settings):
        super().__init__(daemon=True)
        self.s = settings
        self.events = queue.Queue()
        self.running = False             # collector on/off (UI button / F8)
        self.dry_run = False
        self.stop_flag = False
        self.T = rb.Templates()
        self.rp_templates = rp.load_templates()
        # collector state
        self.ptr = ec.Pointer()
        self.target, self.target_since, self.missing = None, 0.0, 0
        self.skip, self.flake_hist, self.flake_ignore = [], [], []
        self.star_tracker, self.last_star_scan, self.stars_caught = stars.StarTracker(), 0.0, 0
        self.mouse_state, self.hidden_since, self.status = {}, None, ""
        # rainbow state
        self.rb_streak, self.rb_last_alert = 0, 0.0
        self.bomb_pending = 0.0          # when a spotted floor is waiting for the auto-bomber
        self.step_pending = 0.0          # when a bombed floor has cleared and a floor move is due
        self.floor_bombed = False
        self.tg_wrong, self.tg_last_warn, self.tg_warned = 0, 0.0, False
        # resource reading
        self.pending = None              # last raw bar read (needs to repeat to be accepted)
        self.cand = None                 # (icon image, times seen) for a possible new resource
        self.max_seen = 0                # most resources seen on the bar in one accepted reading
        self.bar_reads = collections.deque(maxlen=5)   # last full bar readings (each value = their median)
        self.bar_ring = collections.deque(maxlen=10)   # (time, reading, bar image) for drop evidence
        self.last_slow = 0.0
        self.D = hud.Digits()
        self.E = enemies.Enemies(save_new="--no-lock" not in sys.argv)
        self.last_hud = 0.0
        # stats panel
        self.G = stats.Glyphs()
        self.EG = enemy_stats.Glyphs()
        self.HD = enemy_stats.HpDigits()          # digits on the enemy's red health bar (deep reads)
        self.deep_keep = False                   # deep enemy stats: our panel is meant to be up
        self.deep_run, self.deep_seen = None, set()   # (wave, enemy) already recorded this run
        self.deep_frames, self.deep_pic_keys = [], set()
        self.ebook = enemy_stats.Book(write="--no-lock" not in sys.argv)
        self.enemy_opened = {}           # (mode, run, wave, enemy) -> times the enemy panel was opened
        self.stats_due = False           # only when you press "Read stats now" (no read at startup)
        self.stats_next_try = 0.0
        # Refinery tab (upgrade levels): only when you press "Read refinery upgrades", never on its own
        self.refinery_due = False
        self.refinery_next_try = 0.0
        self.refinery_tries = 0
        # Snowflakes tab (upgrade levels): only on "Read snowflake upgrades" (no read at startup)
        self.snow_due = False
        self.snow_next_try = 0.0
        self.snow_tries = 0
        self.keeper = keepgame.Keeper()   # "Keep the game open" (off unless ticked; the home desktop)
        # stops clicking if the game (re)opens on a different save (Dec 21: a fresh save after a restart)
        self.savecheck = savecheck.SaveCheck(savecheck.last_gems(GEMS_CSV), time.time())
        self.game_gone = False
        # the work-hours lock watch (home desktop, settings key work_lock): pauses freebies if got around
        self.worklock = worklock.Watch(os.path.join(HERE, "data", "worklock.json"), write=not TESTING)
        self.clicks = ec.ClickWatch()    # pauses the helper for a few seconds after you click the game
        self.clicks.start()
        self.touching = False
        self.last_wave_ok = 0.0
        self.last_pets = 0.0
        self.off_fight_since = None      # when the event's Fight view was last lost
        self.next_return_try = 0.0
        self.last_bug_check, self.bug_seen = 0.0, None
        self.next_freebie = time.time() + 120     # first Store check 2 minutes after starting
        self.freebie_force = False                # "Claim now" on the Controls tab
        self.next_barrage = time.time() + 120     # the timed fire-all-bombs chore: first 2 min after starting
        self.barrage_force = False                # "Fire now" on the Controls tab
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
        while not self.stop_flag:
            # one tick about every TICK_PERIOD s (at least a 0.06 s rest between ticks): the same pace
            # as before ticks got faster, so the time saved is CPU saved rather than extra captures
            time.sleep(max(0.06, self.TICK_PERIOD - (time.time() - last)))
            now = last = time.time()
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
                time.sleep(1)
            self.note_tick(now)
        self.ptr.release()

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
    FLAKE_SCAN = 0.3

    def tick(self, now):
        self.tick_stage = "no window"
        top, child = ec.find_windows()
        keep = self.s.get("keep_game_open", False) and not self.dry_run and not TESTING
        away = float(self.s.get("idle_return_s", 90))
        if not top or not child:
            self.ptr.release(); self.set_status("Game window not found"); time.sleep(1)
            self.game_gone = True
            note = self.keeper.missing(now, away) if keep else None
            if note:
                self.log(note)
            return
        if self.game_gone:                   # the game (re)opened: check its gem count against your save
            self.game_gone = False
            self.savecheck.arm(now)
        note = self.keeper.seen(now)
        if note:                             # the helper started it: don't click until the save is confirmed
            self.log(note)
            self.savecheck.arm(now, strict=True)
        self.ptr.top, self.ptr.child = top, child
        self.tick_stage = "no capture"
        img = ec.capture(top)
        if img is None:
            self.ptr.release(); self.set_status("Game minimized - restore it (covered is fine)"); time.sleep(0.5)
            note = self.keeper.minimised(now, top, away) if keep else None
            if note:
                self.log(note)
            return
        if keep:                             # Play Games opens the game at a smaller size: maximise it
            note = self.keeper.check_maximised(now, top, away)
            if note:
                self.log(note)
        self.note_capture(now)
        self.tick_stage = "no canvas"
        cv = ec.find_canvas(img)
        if not cv:
            self.replay.add_frame(img)               # so an F9 replay shows what it was looking at
            self.ptr.release(); self.set_status("Can't find the game area"); time.sleep(0.5); return
        L = ec.Layout(cv)
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        visible = ec.event_visible(hsv, L)
        # corruption mode: the same Fight view, recoloured pink/purple. It counts as "on the Fight
        # view" (nothing tries to switch back). Collecting works there (with its own node finder);
        # the stats panel, pets and the resource bar work there too.
        self.corrupt = corrupt = not visible and ec.corrupt_visible(hsv, L)

        ec.DRY = self.dry_run
        self.clicks.top = top
        self.touching = self.clicks.touching()          # you clicked the game in the last few seconds
        self.tick_stage = "save check"
        if self.save_check_blocks(now, img, L):
            return
        # a spotted floor first: lootbugs, the freebie and the barrage can wait a few seconds
        self.deep_before_chores(now, top, L)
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
                self.floor_bombed = True             # once it clears: maybe move up/down a floor
                self.bd_spotted = now - waited           # for the bomb-timing diagnostics
                self.fire_bombs(top, seq)
                if (not getattr(self, "bomb_followups", 0) and self.s.get("farm_contracts", False)  # not follow-ups
                        and not self.star_farming()):                 # star farming overrules it
                    self.farm_contracts(top)
                return
        self.tick_stage = "chores"
        if self.do_chores(now, top, img, L, visible):
            return
        self.tick_stage = "floor step"
        if self.step_pending and now >= self.step_pending and not self.touching:
            waited = now - self.step_pending
            self.step_pending = 0.0
            if waited <= 60 and not self.star_farming():   # star farming overrules the floor step
                self.step_floor(top)
                return
        self.tick_stage = "close seasonal"
        if self.maybe_close_seasonal(now, top, img, L):
            return
        self.tick_stage = "back to fight"
        if visible or corrupt:
            self.off_fight_since = None
        else:
            self.off_fight_since = self.off_fight_since or now
            if self.maybe_return_to_fight(now, top, img, L):
                return

        self.tick_stage = "reads"
        hud_read = None                                    # (wave read, boss shown, enemy name) this tick
        # Every tick while the enemy panel is up (ours or yours): it hides the wave line except for ~0.5 s
        # between enemies, and reading only every 0.5 s caught one read per gap - the tracker needs two,
        # so it stalled for the rest of the run (Dec 16: run 1434 logged as ending on 367, not ~375).
        if corrupt and enemy_stats.panel_open(img, L):
            self.panel_seen_t = now
        fast = getattr(self, "deep_keep", False) or now - getattr(self, "panel_seen_t", 0) < 3
        if corrupt and now - self.last_hud > (0.1 if fast else 0.5):
            self.last_hud = now
            tr = getattr(self, "track", {}).get("corruption")
            if tr:
                self.wave_steady = tr[0]          # the tracker's last steady wave (blank while it changes)
            ws = getattr(self, "wave_steady", None)
            w = hud.read_wave(img, L, self.D, expect=(ws, ws + 1) if ws else (),
                              expect_best=(self.best_seen,) if getattr(self, "best_seen", None) else ())
            if w is not None:
                self.last_wave_ok = now
                self.best_seen = w[1]
            name = self.E.identify(img, L) if self.s.get("enemy_stats_on", True) or self.s.get("enemy_deep_on") else None
            hud_read = (w, hud.last_boss, name)
            hp = hud.read_health(img, L, self.D)
            self.emit("hud", w, hp, now, name)
            # a digit that reads as a close call every time (since Dec 16 those count as unread) would
            # leave every wave without health, silently: say so (Dec 16: max health 4798, its 9)
            if hp is not None or w is None:
                self.hp_ok_t = now
            elif now - getattr(self, "hp_ok_t", now) > 120 and now - getattr(self, "hp_warn_t", 0) > 600:
                self.hp_warn_t = now
                self.log("Can't read your health for 2 minutes although the wave reads fine - waves are "
                         "being logged without health. (A digit the reader isn't sure of? Tell Claude.)")
        elif visible and now - self.last_hud > 0.5:        # normal mode: only added to the archive
            self.last_hud = now
            w = hud.read_wave(img, L, self.D)
            name = self.E.identify(img, L) if self.s.get("enemy_stats_on", True) or self.s.get("enemy_deep_on") else None
            hud_read = (w, hud.last_boss, name)
            self.emit("hud_n", w, hud.read_health(img, L, self.D), now, name)

        # Stats panel: read it when due, or whenever it's found open (it covers the ore column).
        # Only on the event's Fight view (wave text readable), never while you're using the game.
        fight_view = now - self.last_wave_ok < 2
        if (not visible and not corrupt and not self.touching and now - getattr(self, "last_snow_passive", 0) > 2):
            self.last_snow_passive = now
            boxes = snowtab.read_boxes(img, L, self.G)
            if len(boxes) >= 3:
                got = snowtab.align(boxes)
                if got:
                    self.emit("snowlevels", got)
        # (pet levels used to be read here from the "Lv N" labels left of the playfield; since the Dec 9
        # update the pets walk the playfield path, so they're read from the Snowflakes tab's Event
        # Buddies panels instead, as part of reading the snowflake upgrades)
        if (not self.touching and not self.dry_run and fight_view and now >= self.stats_next_try
                and "--no-lock" not in sys.argv
                and self.stats_due):
            self.set_status("Reading your stats…")
            res = self.read_stats(top, L)
            if res and res[0]:
                self.stats_due, self.stats_tries = False, 0
                self.emit("stats", res[0], res[1], now, self.stats_missing)
                self.snow_next_try = max(self.snow_next_try, time.time() + 3)   # let the game settle first
            else:
                self.stats_tries = getattr(self, "stats_tries", 0) + 1
                if self.stats_tries >= 3:
                    self.stats_due, self.stats_tries = False, 0
                    self.emit("stats_failed")
                else:
                    self.stats_next_try = now + 20
                    self.log("Couldn't read the stats panel this time - will try again shortly.")
            return
        # Snowflakes tab: switches tabs, so only when due (the button) and you're not clicking
        if (not self.touching and not self.dry_run and fight_view and now >= self.snow_next_try
                and "--no-lock" not in sys.argv and self.snow_due and not self.stats_due):
            self.set_status("Reading your snowflake upgrades…")
            lv = self.read_snow_tab(top)
            if lv:
                self.snow_due, self.snow_tries = False, 0
                self.emit("snowlevels", lv)
                self.emit("snow_read", len(lv), self.pet_panel)
                if self.pet_panel:
                    self.emit("pets_panel", self.pet_panel)
            else:
                self.snow_tries += 1
                if self.snow_tries >= 3:
                    self.snow_due, self.snow_tries = False, 0
                    self.emit("snow_failed")
                else:
                    self.snow_next_try = time.time() + 20
                    self.log("Couldn't read the Snowflakes tab this time - will try again shortly.")
            return
        # Refinery tab: only after you press the button, and only while you're not clicking the game
        if (not self.touching and not self.dry_run and fight_view and now >= self.refinery_next_try
                and "--no-lock" not in sys.argv and self.refinery_due and not self.stats_due and not self.snow_due):
            self.set_status("Reading your refinery upgrades…")
            rows = self.read_refinery_tab(top)
            if rows:
                self.refinery_due, self.refinery_tries = False, 0
                self.emit("refinery", rows)
            elif rows is not None:                       # None: you took over - leave it to you
                self.refinery_tries += 1
                if self.refinery_tries >= 3:
                    self.refinery_due, self.refinery_tries = False, 0
                    self.emit("refinery_failed")
                else:
                    self.refinery_next_try = time.time() + 20
                    self.log("Couldn't read the Refinery tab this time - will try again shortly.")
            else:
                self.refinery_due = False
            return

        if hud_read and self.maybe_enemy_stats(now, top, img, L, hud_read, "corruption" if corrupt else "normal"):
            return
        if hud_read and corrupt and self.deep_tick(now, top, img, L, hud_read):
            return

        # floors are watched for the chime *or* the bomber: switching the chime off mustn't stop the bomber
        self.tick_stage = "floor watch"
        self.feed_floor(img, L)
        self.zone_check(now, img, L)
        # re-learn the bomb menu's spots for rapid fire (e.g. after you clicked the game), off the clock
        if (self.bomber_active() and not self.touching and not self.bomb_pending and self.idle_for(now) > 3
                and now - getattr(self, "bomb_mem_try", 0) > 10):
            self.bomb_mem_try = now
            keys = [k for k in self.s.get("bomb_seq", []) if k in bombs.BOMBS]
            if keys and not self.bomb_cache_ok(L, keys) and bombs.menu_open(img, L):
                self.remember_bomb_menu(img, L)
        if now - self.last_slow > 1.0:
            self.last_slow = now
            self.tick_stage = "slow checks"
            self.slow_checks(img, L, top, visible)

        self.tick_stage = "paused"
        if not self.running:
            self.ptr.release(); self.set_status("Collector paused"); return
        self.tick_stage = "star farming"
        if self.star_farming() and self.star_farm_check(now, top, img, L):
            return
        self.tick_stage = "stars"
        if self.s.get("stars_on", False):
            self.note_star_look()
            self.star_step(now, img, L)            # even while you're using the game (one quick tap)
        self.tick_stage = "collect"
        self.collect(now, top, hsv, L, visible)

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

    def star_farming(self):
        return bool(self.s.get("star_farm_on", False) and self.s.get("star_farm"))

    STAR_CHECK = 10.0     # s between looks at the telescope badge

    def star_farm_check(self, now, top, img, L):
        """Star farming: keep the game on the floor where the chosen star spawns. The telescope
        badge (middle-left of the mining screen) is the judge: it only shows on a floor where a star
        is spawning, with that star's symbol. Looked at every STAR_CHECK s, and a few seconds after
        each :00 / :30 (when the game moves the stars). Missing twice in a row, or showing another
        star's symbol -> travel there through the Stargazing menu, once you're away from the game.
        -> True if it travelled (or tried) this tick."""
        due = now - getattr(self, "star_check_t", 0) >= self.STAR_CHECK
        lt = time.localtime(now)
        rot = lt.tm_min % 30 == 0 and 3 <= lt.tm_sec <= 15 and now - getattr(self, "star_check_t", 0) >= 3
        if not (due or rot):
            return False
        self.star_check_t = now
        name = self.s.get("star_farm")
        sym = chores.star_badge(img, L)
        ref = self.star_badge_ref(name)
        if sym is not None and ref is not None and chores.same_symbol(ref, sym):
            self.star_misses = 0
            return False
        # no badge, another star's badge, or this star's badge not learned yet (travel once to learn it)
        self.star_misses = getattr(self, "star_misses", 0) + 1
        if self.star_misses < 2 and ref is not None:
            self.star_check_t = now - self.STAR_CHECK + 3                  # look again in 3 s
            return False
        if self.dry_run or "--no-lock" in sys.argv:
            if self.star_misses == 2:
                self.log(f"Star farming: not on the {name} floor - would travel there now (dry run).")
            return False
        if self.touching or self.idle_for(now) < float(self.s.get("idle_return_s", 90)):
            if not getattr(self, "star_wait_said", False):
                self.star_wait_said = True
                self.log(f"Star farming: not on the {name} floor - will travel there once you're away.")
            return False
        if now < getattr(self, "star_travel_next", 0):
            return False
        self.star_wait_said = False
        why = "no telescope badge" if sym is None else ("badge symbol not learned yet" if ref is None
                                                         else "the badge shows another star")
        self.log(f"Star farming: {why} - travelling to the {name} floor.")
        self.save_shot(img, "starfarm")
        self.star_travel(top, L, name)
        return True

    def star_badge_ref(self, name):
        """The badge symbol of star `name`, as learned right after travelling to it (kept in data/)."""
        refs = self.__dict__.setdefault("star_refs", {})
        if name not in refs:
            f = os.path.join(STAR_BADGES, name + ".png")
            refs[name] = cv2.imread(f) if os.path.exists(f) else None
        return refs[name]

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

    def _wait_for(self, top, L, find, tries=10, pause=0.3):
        for _ in range(tries):
            time.sleep(pause)
            if self.took_over():
                return None, L, None
            img, L = self._frame_keep(top, L)
            if img is None:
                return None, L, None
            p = find(img, L)
            if p:
                return img, L, p
        return img, L, None

    def star_travel(self, top, L, name):
        """X button -> Stargazing -> (Stars page) -> the chosen star's red up-arrow -> back to the
        event's Fight view. Every tap is on something recognised by picture; on the Stargazing
        menu only the Stars page tab and the card's own arrow are ever tapped (never the buy or
        upgrade buttons), and the list is only scrolled by dragging on empty sky beside the cards."""
        self.star_travel_next = time.time() + 120                  # if anything fails: not again for 2 min
        self.ptr.release(); self.target = None
        who = "Star farming"
        img, L = self._frame_keep(top, L)
        if img is None:
            return
        if not chores.stargazing_button(img, L) and not chores.star_tab(img, L):
            x = chores.menu_x(img, L)
            if not x:
                self.log(f"{who}: can't see the X (main menu) button below the event - didn't travel.")
                return
            self.ptr.tap(*x)
            img, L, p = self._wait_for(top, L, chores.stargazing_button)
            if not p:
                self.log(f"{who}: opened the main menu but can't see the Stargazing button - going back.")
                self.star_leave(top, L)
                return
        if not chores.star_tab(img, L):
            self.ptr.tap(*chores.stargazing_button(img, L))
            img, L, p = self._wait_for(top, L, chores.star_tab)
            if not p:
                self.log(f"{who}: tapped Stargazing but its menu didn't show - going back.")
                self.star_leave(top, L)
                return
        arrow = chores.star_card_arrow(img, L, name)
        if not arrow:                                 # maybe on the Upgrades page: the Stars tab
            self.ptr.tap(*chores.star_tab(img, L))
            img, L, arrow = self._wait_for(top, L, lambda i, l: chores.star_card_arrow(i, l, name), tries=6)
        # Not on screen: scroll the list by dragging on the empty sky beside the cards. The game
        # remembers where the list was left, so the card can be above or below (Dec 21: Aries at the
        # top was never found by scrolling down only). Which way: the cards are in zodiac order, so
        # a known card on screen tells. The list can be scrolled past its end into empty sky: moving
        # into it means "turn round"; already in it, keep going until cards come back (empty from the
        # start: which end is unknown - 4 drags up, then down twice as far). Cards nobody knows: keep
        # going until the list stops moving, then turn round (once).
        find = lambda i, l: chores.star_card_arrow(i, l, name)
        way, was_empty, turns, blind = None, False, 0, 0
        for _ in range(20):
            if arrow or img is None or self.took_over():
                break
            want = chores.star_list_direction(img, L, name)
            if want in (1, -1):
                way, blind = want, 0
            elif want == 0:
                if not was_empty:
                    way, blind = (-way, 0) if way else (-1, 1)
                elif blind:
                    blind += 1
                    if blind == 5:
                        way = -way
            was_empty = want == 0
            way = way or 1
            before = chores.star_cards_view(img, L)
            self.drag(top, L, *((820, 420) if way > 0 else (420, 820)), x=1440)
            img, L, arrow = self._wait_for(top, L, find, tries=4)
            if (not arrow and img is not None and want is None
                    and chores.same_view(before, chores.star_cards_view(img, L))):
                turns += 1                            # the list didn't move: this end is reached
                if turns > 1:
                    break
                way = -way
        if arrow:                                     # the list may still glide after a scroll:
            steady = False                            # tap only once the arrow stays put
            for _ in range(6):
                time.sleep(0.3)
                img, L = self._frame_keep(top, L)
                now_at = find(img, L) if img is not None else None
                if not now_at:
                    break
                steady = abs(now_at[0] - arrow[0]) <= 3 and abs(now_at[1] - arrow[1]) <= 3
                arrow = now_at
                if steady:
                    break
            if not steady:
                arrow = None
        if not arrow:
            if not self.took_over():
                self.log(f"{who}: couldn't find the {name} card in the Stargazing menu - going back.")
                self.emit("needs_you", f"Star farming couldn't find the {name} card in the Stargazing menu.")
                self.star_leave(top, L)
            return
        self.ptr.tap(*arrow)
        time.sleep(1.5)
        self.star_leave(top, L)
        img, L = self._frame_keep(top, L)
        sym = chores.star_badge(img, L) if img is not None else None
        if sym is not None:
            self.__dict__.setdefault("star_refs", {})[name] = sym
            self.star_misses, self.star_travel_next = 0, 0
            try:
                os.makedirs(STAR_BADGES, exist_ok=True)
                cv2.imwrite(os.path.join(STAR_BADGES, name + ".png"), sym)
            except Exception:
                pass
            self.log(f"{who}: travelled to the floor where {name} stars are spawning.")
        else:
            self.log(f"{who}: tapped {name}'s arrow, but the telescope badge isn't showing - will try again in 2 min.")

    def star_leave(self, top, L):
        """Out of the main menu / Stargazing and back to the event's Fight view."""
        for _ in range(3):
            img, L = self._frame_keep(top, L)
            if img is None or self.took_over():
                return
            if not (chores.star_tab(img, L) or chores.stargazing_button(img, L)):
                break
            x = chores.menu_x(img, L)
            if not x:
                break
            self.ptr.tap(*x)
            time.sleep(0.8)
        if not self.back_to_fight(top):
            self.log("Star farming: couldn't get back to the event's Fight view.")

    STAR_SCAN = 0.15      # s between star scans (~16 ms of CPU each)
    STAR_TAPS = 3         # taps on one star before giving up on it
    STAR_RETAP = 0.45     # s to wait after a tap before deciding it missed
    STAR_GONE = 0.3       # a caught star vanishes within ~0.15 s of the tap (filmed Dec 15): seen later = missed

    def star_step(self, now, img, L):
        """Shooting stars on the base mining screen: find them (stars.find_stars), follow each one
        (stars.StarTracker) and tap it once it's clearly a drifting star, aimed a little ahead of
        where it's going. Never inside the game's own buttons and panels (stars.NO_TAP). A star
        that vanishes after a tap counts as caught; one still there gets up to STAR_TAPS taps."""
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

    # ---------------------------------------------------------- stats panel
    def read_panel(self, top, L, bar, is_open, read_once, vote):
        """Open a panel by tapping `bar`, read it several times, close it again.
        -> (values, number of reads) or None."""
        self.ptr.release()
        self.target = None
        x, y = L.pt(*bar)
        img = ec.capture(top)
        if img is None:
            return None
        opened = is_open(img, L)
        for attempt in range(2):                # a tap can be lost (e.g. during a wave fade): one retry
            if opened:
                break
            self.ptr.tap(x, y)
            for _ in range(6):
                time.sleep(0.2)
                img = ec.capture(top)
                if img is not None and is_open(img, L):
                    opened = True
                    break
        if not opened:
            return None
        reads = []
        for _ in range(6):                      # several reads: snowflakes drift over the panels
            img = ec.capture(top)
            if img is not None and is_open(img, L):
                reads.append(read_once(img, L, self.G))
            time.sleep(0.3)
        for _ in range(3):                      # always close it again: it covers the playfield
            img = ec.capture(top)
            if img is None or not is_open(img, L):
                break
            self.ptr.tap(x, y)
            time.sleep(0.6)
        return vote(reads), len(reads)

    def drag(self, top, L, y_from, y_to, x=1200):
        """A finger-style drag on the event panel (used to scroll the Snowflakes list)."""
        u_ = ctypes.windll.user32
        x0, y0 = L.pt(x, y_from)
        x1, y1 = L.pt(x, y_to)
        lp = self.ptr._lp
        u_.PostMessageW(self.ptr.child, 0x200, 0, lp(x0, y0))
        u_.PostMessageW(self.ptr.child, 0x201, 1, lp(x0, y0))
        for i in range(1, 13):
            time.sleep(0.03)
            u_.PostMessageW(self.ptr.child, 0x200, 1, lp(x0, int(y0 + (y1 - y0) * i / 12)))
        time.sleep(0.15)
        u_.PostMessageW(self.ptr.child, 0x202, 0, lp(x1, y1))

    def _frame(self, top):
        img = ec.capture(top)
        if img is None:
            return None, None, False
        cv = ec.find_canvas(img)
        if not cv:
            return None, None, False
        L = ec.Layout(cv)
        self.feed_floor(img, L)
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        return img, L, ec.event_visible(hsv, L) or ec.corrupt_visible(hsv, L)

    def feed_floor(self, img, L):
        """Every frame captured - also those taken while bombing, farming contracts or claiming the
        freebie - goes to the rainbow-floor check (at most every ~0.2 s). Without this the check
        was blind for 5-10 s after a bombing, so a cleared floor followed by another rainbow floor
        looked like the bombed floor still being there."""
        self.replay.add_frame(img)
        now = time.time()
        if ((self.s.get("rainbow_ping", True) or self.s.get("bomber_on", False))
                and now - getattr(self, "last_floor", 0) > 0.05):
            self.last_floor = now
            self.floor_check(img, L)

    def go_fight(self, top):
        """Tap the event's Fight tab until the Fight view shows. Only taps while the Fight tab
        button is actually seen there (on another screen, e.g. the Store, that spot is something else)."""
        for _ in range(6):
            if self.clicks.touching():          # you started using the game: leave it to you
                return False
            img, L, vis = self._frame(top)
            if img is None or vis:
                return vis
            if not snowtab.fight_button_seen(img, L):
                return False
            self.ptr.tap(*L.pt(*snowtab.FIGHT_TAB))
            time.sleep(1.0)
        return False

    def idle_for(self, now):
        """Seconds since you last used the game (a click, the mouse moving over it, a key pressed
        while it's in front), counted from when the helper started at most."""
        return self.clicks.idle_s(now)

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
        self.target = None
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

    def back_to_fight(self, top):
        """From anywhere in the game: the Event button (if the event panel isn't showing), then the
        Fight tab. -> True if the Fight view is showing afterwards. Every tap is on a button that
        was recognised first; on an unknown screen (a popup, a menu) nothing is tapped."""
        img, L, vis = self._frame(top)
        if img is None or vis:
            return vis
        if not snowtab.fight_button_seen(img, L):
            eb = chores.event_button(img, L)
            if not eb:
                return False
            self.ptr.tap(*eb)
            for _ in range(8):                  # the panel fades in: look for ~4 s, not just once
                time.sleep(0.5)
                if self.clicks.touching():      # you started using the game: leave it to you
                    return False
                img, L, vis = self._frame(top)
                if img is None or vis:
                    return vis
                if snowtab.fight_button_seen(img, L):
                    break
        return self.go_fight(top)

    def maybe_close_seasonal(self, now, top, img, L):
        """The "Seasonal (Christmas)" menu is open (it covers the playfield, so nothing can be
        collected and the Fight view isn't recognised): once you haven't clicked the game for 30 s,
        tap its button to close it. Only when the open menu and its up-arrow are recognised."""
        if (self.dry_run or "--no-lock" in sys.argv or self.touching or now < getattr(self, "seasonal_next", 0)
                or not ec.seasonal_menu_open(img, L)):
            return False
        if self.idle_for(now) < 30:
            return False
        self.seasonal_next = now + 10
        self.ptr.release()
        self.target = None
        self.ptr.tap(*L.pt(*ec.SEASONAL_BTN))
        for _ in range(10):
            time.sleep(0.2)
            img2 = ec.capture(top)
            if img2 is not None and not ec.seasonal_menu_open(img2, L):
                self.log("Closed the Seasonal (Christmas) menu - it was covering the playfield.")
                return True
        self.log("Tapped the Seasonal (Christmas) menu's button to close it, but it's still open - will try again.")
        return True

    def maybe_return_to_fight(self, now, top, img, L):
        """Game left off the event's Fight view (another event tab, the Store, the base game's own
        menus) and you haven't clicked it for the time set on the Controls tab: open the Event
        panel and its Fight tab so waves get recorded and collecting goes on.
        Only taps the Event and Fight buttons, and only when they are recognised on screen; a
        closed or minimized game is never touched (tick() stops before this)."""
        wait = float(self.s.get("idle_return_s", 90))
        if (not self.s.get("idle_return_on", True) or now - self.off_fight_since < 5
                or self.idle_for(now) < wait or now < self.next_return_try
                or self.dry_run or "--no-lock" in sys.argv):
            return False
        self.next_return_try = now + max(60.0, wait)       # don't keep trying on a screen we can't handle
        idle = int(self.idle_for(now))
        if not (snowtab.fight_button_seen(img, L) or chores.event_button(img, L)):
            if not getattr(self, "said_cant_return", False):
                self.log("The game is off the event's Fight view, but I can't see the Event or Fight button "
                         "(a popup or menu is open), so I'm leaving it alone.")
                self.emit("needs_you", "The game is stuck off the event's Fight view (a popup or menu I can't handle) - "
                                         "please take a look.")
                self.said_cant_return = True
            return False
        self.said_cant_return = False
        self.ptr.release()
        self.target = None
        if self.back_to_fight(top):
            self.off_fight_since = None
            self.log(f"You hadn't used the game for {idle} s - switched it back to "
                     "the event's Fight view" + ("." if self.running else " (collector is paused - press Start to collect)."))
        elif self.clicks.touching():
            self.log("Was switching the game back to the event's Fight view, but you started using it - stopped.")
        else:
            self.log("Couldn't switch the game back to the event's Fight view - will try again later.")
        return True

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
        """You clicked the game: stop a chore where it is."""
        if self.clicks.touching():
            self.log("You clicked the game - stopped what I was doing and left it to you.")
            return True
        return False

    def do_chores(self, now, top, img, L, visible):
        """Lootbugs and the Store's Freebie, when you haven't clicked the game for a while.
        -> True if it did something (the frame is stale then)."""
        if self.dry_run or "--no-lock" in sys.argv or self.touching:
            return False
        if now - getattr(self, "chore_done_t", 0) < 1.0:
            return False                                 # a look for stars between two chores
        # a star drifting across right now: the chores (6-10 s blind) can wait until it's tapped
        if now - getattr(self, "star_live_t", 0) < 0.6:
            self.chore_wait_t = getattr(self, "chore_wait_t", 0) or now
            if now - self.chore_wait_t < 30:
                return False
        self.chore_wait_t = 0
        if self._do_chores(now, top, img, L, visible):
            self.chore_done_t = time.time()
            return True
        return False

    def _do_chores(self, now, top, img, L, visible):
        idle = self.idle_for(now) >= float(self.s.get("idle_return_s", 90))
        force = self.freebie_force
        if self.s.get("lootbug_on", True) and idle and now - self.last_bug_check > 3:
            self.last_bug_check = now
            # Dec 21 (desktop): a popup that opened after loot_bug stopped waiting stayed open for good,
            # hiding the mine and blocking the switch back to Fight. Any open lootbug popup is finished
            # off the same way (the two approved Buy All offers, then its X).
            px = chores.lootbug_popup_x(img, L)
            if px:
                self.bug_seen = None
                self.log("A lootbug's popup is open - finishing it off.")
                self.finish_bug_popup(top, img, px)
                return True
            bug = chores.lootbug(img, L)
            if bug and self.bug_seen and abs(bug[0] - self.bug_seen[0]) < 30 and abs(bug[1] - self.bug_seen[1]) < 30:
                self.bug_seen = None
                self.loot_bug(top, bug)
                return True
            self.bug_seen = bug                      # needs to be seen twice in a row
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
        self.ptr.release(); self.target = None
        self.ptr.tap(*bug)
        x = None
        taps = 1
        for i in range(20):                          # the popup takes a moment (on the desktop up to ~5 s)
            time.sleep(0.4)
            img, L, _ = self._frame(top)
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
        img, L, _ = self._frame(top)
        x = chores.lootbug_popup_x(img, L) if img is not None else None
        if not x:
            self.log("Looted a lootbug; its popup closed by itself.")
            self.emit("lootbug", time.time())
            return
        for _ in range(2):
            self.ptr.tap(*x)                         # only the popup's own X: it also has gem Buy buttons
            time.sleep(1.0)
            img, L, _ = self._frame(top)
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
        for _ in range(len(chores.BUG_BUY)):
            if self.took_over():
                return False
            img, L, _ = self._frame(top)
            if img is None:
                return False
            todo = [o for o in chores.lootbug_offers_to_buy(img, L) if o[0] not in done]
            if not todo:
                return True
            name, (x, y) = todo[0]
            self.ptr.tap(x, y)
            done.add(name)
            time.sleep(1.2)
            img, L, _ = self._frame(top)
            if img is None or not chores.lootbug_popup_x(img, L):
                self.log(f"Lootbug: tapped Buy All for {name}, and the popup changed - check that it went through.")
                return False
            if any(n == name for n, _ in chores.lootbug_offers_to_buy(img, L)):
                self.log(f"Lootbug: tapped Buy All for {name}, but it didn't go through (still listed) - not trying again.")
            else:
                self.log(f"Lootbug: bought {name} (Buy All).")
        return True

    def fire_bombs(self, top, seq=None):
        """The floor auto-bomber: open the bomb menu if it's closed, then for each bomb picked on the
        Controls tab select it (checked by its yellow frame) and press Fire. Every tap is on
        something recognised by picture; Fire All and the fire-mode button are never pressed."""
        seq = [k for k in (seq or self.s.get("bomb_seq", ["transmuter", "plenty"])) if k in bombs.FLOOR_CHOICES]
        if not seq:
            return
        self.ptr.release(); self.target = None
        t0 = time.time()
        self.bd = []                                   # diagnostics: what each step took (hits/bomb_diag.txt)
        left = self.rapid_fire(top, seq, t0)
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
            img, L, _ = self._frame(top)
            if img is None:
                break
        if fired:
            runs = []                                  # "Infinity Bomb x3" rather than the name three times
            for n in fired:
                if runs and runs[-1][0] == n:
                    runs[-1][1] += 1
                else:
                    runs.append([n, 1])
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
                    and c["t"] > self.clicks.last_click and c["t"] > getattr(self, "barrage_last", 0)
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
        img, L, _ = self._frame(top)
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
        img2, L2, _ = self._frame(top)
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
        img, L, _ = self._frame(top)
        if img is None or not bombs.menu_open(img, L):
            return
        if not self.bomb_cache_ok(L, [k for k in seq if k in bombs.BOMBS]):
            self.remember_bomb_menu(img, L)            # for the next floor's rapid fire (~0.3 s, off the clock)
        if bombs.selected(img, L, key):
            return
        p = bombs.bomb_tap_point(img, L, key)
        if p:
            self.ptr.tap(*p, hold=0.05)

    def farm_contracts(self, top):
        """After bombing a floor: tap the Contracts menu shortcut, its up-arrow button once, then
        Event and Fight to get back. Each tap is on a button recognised by picture."""
        if self.took_over():
            return
        img, L, _ = self._frame(top)
        if img is None:
            return
        up = chores.contract_up(img, L)              # the Contracts menu may already be open
        if not up:
            btn = chores.contracts_button(img, L)
            if not btn:
                self.log("Farm Contracts: the Contracts button isn't in the menu shortcut bar - skipped.")
                if time.time() >= getattr(self, "contracts_warned", 0):
                    self.contracts_warned = time.time() + 3600
                    self.emit("needs_you", "Farm Contracts: the Contracts button isn't in the three menu shortcut "
                                           "slots at the bottom of the game - please put it there.")
                return
            self.ptr.tap(*btn)
            for _ in range(8):                         # the menu slides in: look for ~4 s
                time.sleep(0.5)
                if self.took_over():
                    return
                img, L, _ = self._frame(top)
                up = chores.contract_up(img, L) if img is not None else None
                if up:
                    break
        if up:
            self.ptr.tap(*up)
            time.sleep(0.6)
            self.log("Farm Contracts: tapped the contract's up-arrow.")
        else:
            self.log("Farm Contracts: opened Contracts, but its up-arrow button didn't show - going back.")
        if self.took_over():
            return
        if not self.back_to_fight(top):
            self.log("Farm Contracts: couldn't get back to the event's Fight view.")
            self.emit("needs_you", "Farm Contracts: I couldn't get back to the event's Fight view - please switch back.")

    def open_bomb_menu(self, top, who, why):
        """Open the mine's bomb menu (tapping the bomb-pot button only while it shows as closed).
        -> the latest (img, L), or (None, None) if it couldn't be opened (you're told why)."""
        img, L, _ = self._frame(top)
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
            img, L, _ = self._frame(top)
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
                img, L, _ = self._frame(top)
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
        for attempt in range(3):                        # press Fire All until it asks to confirm
            if self.took_over():
                return None, None, "stop"
            if bombs.button_colour(img, L, pt) != "orange":
                self.ptr.tap(*pt)  # standard 0.05 s hold (checked and retried)
            for _ in range(15):                         # ~1.2 s, checked often
                time.sleep(0.08)
                img, L, _ = self._frame(top)
                if img is None:
                    return None, None, "stop"
                if bombs.button_colour(img, L, pt) == "orange":
                    asked = True
                    break
            if asked:
                break
            if slot_changed():
                # with a single bomb left the game fires it straight away, without asking
                self.log(f"{who}: fired the last {name} (the game didn't ask to confirm a single one).")
                img, L = back(img, L)
                return img, L, ("stop" if img is None else "fired")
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
                img, L, _ = self._frame(top)
                if img is None:
                    return None, None, "stop"
                if bombs.button_colour(img, L, pt) != "orange":
                    fired = True
                    break
            if fired:
                break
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
        self.ptr.release(); self.target = None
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
    STEP_DELAY = 2.5                         # s after the bombed floor clears before tapping the arrow

    def step_floor(self, top):
        """After a bombed floor clears: tap the mine's up or down arrow once, only where its
        picture (templates/nav/floor_up / floor_down) is recognised."""
        way = self.s.get("floor_step", "off")
        if way not in ("up", "down"):
            return
        img, L, _ = self._frame(top)
        if img is None:
            return
        sc, p = chores.find(img, L, "floor_" + way, self.FLOOR_BTN_AREA)
        if sc < 0.9 or p is None:
            self.bomber_stuck(f"Floor bomber: the floor cleared, but I can't see the {way} arrow - didn't move.")
            return
        t = chores.tpl("floor_" + way, L.s)
        pt = (p[0] + t.shape[1] // 2, p[1] + t.shape[0] // 2)
        if self.dry_run or "--no-lock" in sys.argv:
            self.log(f"Floor bomber: would move {way} a floor now (dry run - nothing tapped).")
            return
        def bg(im):                                   # the floor's ground colour (median B, G, R)
            x0, y0, x1, y1 = L.box((180, 160, 760, 600))
            h = im[max(0, y0):y1, max(0, x0):x1]
            return np.array([np.median(h[..., c]) for c in range(3)], float)
        before = bg(img)
        self.ptr.release(); self.target = None
        self.ptr.tap(*pt, hold=0.2)
        changed = False
        for _ in range(8):                            # the game takes ~1.2 s to show the new floor
            time.sleep(0.4)
            img2, _, _ = self._frame(top)
            if img2 is not None and np.abs(bg(img2) - before).max() > 12:
                changed = True
                break
        self.log(f"Floor bomber: the bombed floor cleared - tapped {way} a floor"
                 + (" (the ground changed)." if changed else
                    " (the ground looks the same - fine if the next floor shares its look)."))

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
                img, L, _ = self._frame(top)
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
        self.ptr.release(); self.target = None
        opened = False
        for attempt in range(3):                    # make sure the Store really opened before searching it
            if attempt and self.took_over():
                return
            self.ptr.tap(*sb)  # standard 0.05 s hold (checked and retried)
            for _ in range(8):
                time.sleep(0.25)
                img, L, _ = self._frame(top)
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
            img, L, _ = self._frame(top)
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
                small = cv2.resize(img, None, fx=0.1, fy=0.1)
                if prev is not None and np.abs(small.astype(int) - prev).mean() < 1.0:
                    if direction > 0:
                        break                                  # bottom and top both seen: not there
                    direction = 3                              # hit the bottom: search upwards
                prev = small.astype(int)
                self.wheel(top, L, direction)
            time.sleep(0.7)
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
                    time.sleep(0.5)
                    img, L, _ = self._frame(top)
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
            if not self.back_to_fight(top):
                self.log("Couldn't get back to the event's Fight view after the Store - please switch back.")
                self.emit("needs_you", "The game is stuck off the event's Fight view (a popup or menu I can't handle) - "
                                         "please take a look.")

    def save_shot(self, img, kind):
        try:
            os.makedirs(HITS, exist_ok=True)
            cv2.imwrite(os.path.join(HITS, f"{kind}_{datetime.datetime.now():%Y%m%d_%H%M%S}.png"), img)
        except Exception:
            pass

    def read_refinery_tab(self, top):
        """Switch to the Refinery tab, scroll to the top, read each screenful on the way down, then
        switch back to Fight. Read only: the only taps are the Refinery tab (while the event's tab bar
        is recognised) and drags on the list; buy buttons are never touched.
        -> [rows] (see refinery.Collector.result), [] if the read didn't work, None if you took over."""
        self.ptr.release()
        self.target = None
        try:
            img, L, vis = self._frame(top)
            if img is None or not (vis or snowtab.fight_button_seen(img, L)):
                return []                            # the event's tab bar isn't showing: don't tap
            for _ in range(4):                       # open the tab (a tap can get lost)
                self.ptr.tap(*L.pt(*refinery.REFINERY_TAB))
                time.sleep(1.2)
                img, L, vis = self._frame(top)
                if img is not None and not vis and refinery.on_refinery_tab(img, L):
                    break
                if img is None or not (vis or snowtab.fight_button_seen(img, L)):
                    return []
            else:
                return []
            prev = None
            for _ in range(10):                      # all the way up: drag down until the list stops moving
                if self.took_over():
                    return None
                self.drag(top, L, 420, 820)
                time.sleep(0.8)
                img, L, vis = self._frame(top)
                if img is None:
                    return []
                sig = refinery.list_sig(img, L)
                if prev is not None and refinery.sig_diff(sig, prev) < 1.0:
                    break
                prev = sig
            col, last, stuck = refinery.Collector(), None, 0
            time.sleep(0.6)                          # let the list settle after bouncing off the top
            for _ in range(40):
                if self.took_over():
                    return None
                img, L, vis = self._frame(top)
                if img is None or vis:
                    return []
                sig = refinery.list_sig(img, L)
                if last is not None and refinery.sig_diff(sig, last) < 1.0:
                    if refinery.at_bottom(refinery.thumb(img, L)):
                        break                        # it didn't move and the scrollbar is at the end: done
                    stuck += 1                       # a drag got lost: drag again
                    if stuck > 3:
                        return []
                else:
                    stuck = 0
                    last = sig
                    if not col.add(img, L, self.G):
                        return []
                self.drag(top, L, 820, 620)              # short steps: every row is read on ~3 screens
                time.sleep(1.0)
            return col.result() or []
        finally:
            if not self.clicks.touching():
                if not self.back_to_fight(top):
                    self.emit("needs_you", "I couldn't switch the event back to its Fight view after reading "
                                           "the Refinery tab - please switch back.")

    def read_snow_tab(self, top):
        """Switch to the Snowflakes tab, scroll the list to the very top, read the upgrade
        levels, scroll to Bonus Snowfall, read it, and switch back to Fight.
        -> {pattern row: level} (rows 0-5 and 7) or None.
        The pets are maxed, so their panels at the bottom are no longer read (self.pet_panel = None)."""
        self.ptr.release()
        self.target = None
        self.pet_panel = None
        try:
            img, L, vis = self._frame(top)
            for _ in range(6):                       # open the tab (a tap can get lost)
                if img is not None and not vis and len(snowtab.read_boxes(img, L, self.G)) >= 2:
                    break
                self.ptr.tap(*L.pt(*snowtab.SNOW_TAB))
                time.sleep(1.0)
                img, L, vis = self._frame(top)
            else:
                return None
            # scroll all the way up: drag down until the list stops moving
            prev = None
            for _ in range(10):
                self.drag(top, L, 420, 820)
                time.sleep(0.8)
                img, L, vis = self._frame(top)
                sig = [(round(y), a, b) for y, a, b in snowtab.read_boxes(img, L, self.G)]
                if sig and sig == prev:
                    break
                prev = sig
            reads = []
            for _ in range(3):
                img, L, vis = self._frame(top)
                got = snowtab.align(snowtab.read_boxes(img, L, self.G))
                if got and 0 in got:                 # row 0 visible: we really are at the top
                    reads.append(got)
                time.sleep(0.3)
            # scroll down to the Active Upgrades for Bonus Snowfall (after a pause: a drag while the
            # list is still bouncing back from the top can get lost)
            time.sleep(0.6)
            self.drag(top, L, 760, 460)
            time.sleep(1.0)
            for _ in range(3):
                img, L, vis = self._frame(top)
                got = snowtab.align(snowtab.read_boxes(img, L, self.G))
                if got and 7 in got:
                    reads.append({7: got[7]})
                time.sleep(0.3)
            # (the pets' levels used to be read here too, from the Event Buddies panels at the
            # bottom of the list; both pets are at their maximum level now, so that's skipped)
            out = {}
            for row in list(range(6)) + [7]:
                vals = [r[row] for r in reads if row in r]
                if vals and vals.count(max(set(vals), key=vals.count)) >= 2:
                    out[row] = max(set(vals), key=vals.count)
            return out or None
        finally:
            if not self.go_fight(top):
                self.log("Couldn't switch the game back to the Fight tab - please do it once.")

    # ---------------------------------------------------------- enemy stats panel
    def maybe_enemy_stats(self, now, top, img, L, hud_read, mode):
        """Open the enemy panel when something whose stats aren't known yet is being fought:
        the Snow King on a boss wave, or (wave 25+) a regular enemy. Only when the tracker has
        the wave confirmed and steady, you're not using the game, and the panel is shut (one you
        opened yourself is left alone). -> True if the panel was opened (this tick is used up)."""
        w, boss_shown, name = hud_read
        if (getattr(self, "enemy_ours", False) and not getattr(self, "deep_keep", False)
                and not self.touching and not self.dry_run
                and enemy_stats.panel_open(img, L) and now >= getattr(self, "enemy_next", 0)):
            # we opened it and haven't seen it properly closed since (the game keeps the panel
            # expanded for every new enemy until it's tapped shut). It hides the wave line: close it.
            self.enemy_next = now + 3
            closed = self.close_enemy_panel(top, L)
            if closed:
                self.enemy_close_fails = 0
            elif closed is not None:        # (None: a rainbow floor came up - try again after bombing it)
                self.enemy_close_fails = getattr(self, "enemy_close_fails", 0) + 1
                if self.enemy_close_fails >= 3:
                    # don't keep the helper tied up fighting it (each try takes up to 10 s)
                    self.enemy_ours, self.enemy_close_fails = False, 0
                    self.emit("needs_you", "The enemy panel won't close - please tap the enemy's health bar "
                                           "to close it (it hides the wave number, so runs aren't tracked "
                                           "while it's open).")
                else:
                    self.log("Enemy stats: the game didn't close the enemy panel - will try again.")
            return True
        if not self.s.get("enemy_stats_on", True) or not name or self.touching or self.dry_run:
            return False
        track = getattr(self, "track", {}).get(mode)          # (wave, run_id, build_id) from the tracker
        # (during a boss fight the Snow King stands against the wave line, so it often can't be read:
        # an unreadable line is fine, a different number isn't)
        if not track or (w is not None and track[0] != w[0]) or now < getattr(self, "enemy_next", 0):
            return False
        wave, run_id, build_id = track
        is_boss = wave % 5 == 0 and name in enemies.BOSSES
        if is_boss:
            if name not in enemies.BOSSES:
                return False
        elif wave < 25 or wave % 5 == 0 or name in enemies.BOSSES:
            return False
        deb = self.s.get("enemy_debuffs")
        if deb is None:                                        # totals not entered yet: rows would be wrong
            if not getattr(self, "said_no_debuffs", False):
                self.said_no_debuffs = True
                self.emit("needs_you", "Enemy stats aren't being recorded until you enter your enemy debuff "
                                       "totals on the Stats tab (the enemy panel shows stats after your debuffs).")
            return False
        if self.s.get("enemy_paused"):                         # the wave-5 check found a mismatch
            return False
        sig = enemy_stats.debuff_sig(deb)
        known = self.ebook.known(mode, wave, name, sig)
        check = (known is not None and is_boss and wave == self.ebook.ref_wave(mode, sig, name)
                 and getattr(self, "debuff_checked_run", None) != (mode, run_id))
        if known is not None and not check:
            return False
        inst = (mode, run_id, wave, name)
        opened = self.enemy_opened.get(inst, 0)
        if opened >= 2:                                        # twice per wave is enough; next run again
            return False
        if enemy_stats.panel_open(img, L) or stats.panel_open(img, L):
            return False                                       # a panel is open: you're looking at it
        if "--no-lock" in sys.argv:
            self.enemy_next = now + 30
            self.log(f"Enemy stats: would read {name} on wave {wave} now (test copy - nothing tapped).")
            return False
        self.enemy_next = now + 4
        self.enemy_ours = True                                 # until it's seen closed with an enemy showing
        self.enemy_opened[inst] = opened + 1
        self.ptr.release()
        self.target = None
        x, y = L.pt(*enemy_stats.ENEMY_BAR)
        self.ptr.tap(x, y)
        reads, ok = [], False
        for _ in range(8):
            time.sleep(0.2)
            img2 = ec.capture(top)
            if img2 is not None and enemy_stats.panel_open(img2, L):
                ok = True
                break
        if ok:
            for _ in range(6):
                img2 = ec.capture(top)
                if img2 is None or not enemy_stats.panel_open(img2, L):
                    break
                if self.E.identify(img2, L) != name:           # the closest enemy changed: stop
                    break
                r = enemy_stats.read_once(img2, L, self.EG, self.D)
                if r:
                    reads.append(r)
                time.sleep(0.25)
        if self.close_enemy_panel(top, L) is False:            # always close it again
            self.log("Enemy stats: the game didn't close the enemy panel - will keep trying.")
        # the wave mustn't have changed meanwhile (else the reads may belong to the next wave)
        img2 = ec.capture(top)
        w2 = hud.read_wave(img2, L, self.D) if img2 is not None else None
        track2 = getattr(self, "track", {}).get(mode)
        if not reads or (w2 is not None and w2[0] != wave) or track2 != track:
            return True
        if check:
            # once a run: the reference boss (lowest wave not at a floor) must still look as recorded
            agree = [r for r in reads if all(r.get(d) for d in enemy_stats.DEBUFFS)]
            if len(agree) >= 2 and all(r == agree[0] for r in agree):
                self.debuff_checked_run = (mode, run_id)
                diff = [f"{d} {known[d]} -> {agree[0][d]}" for d in enemy_stats.DEBUFFS if agree[0][d] != known[d]]
                if diff:
                    self.s["enemy_paused"] = True
                    self.emit("enemy_debuff_changed", "; ".join(diff))
            return True
        got = self.ebook.add(mode, wave, name, sig, reads, f"{int(now)}-{run_id}")
        if got:
            row = self.ebook.confirm(mode, wave, name, deb, got, run_id, build_id, is_boss)
            self.emit("enemy_stats", row)
        return True

    # ---------------------------------------------------------------- deep enemy stats (Dec 16)
    # For the wave-500 planner: raw enemy panel stats at waves 200+ ("Record deep enemy stats", off by
    # default). The panel is opened once (one tap on the enemy's health bar) and left expanded: the game
    # hides it whenever no enemy is on screen - about half a second at the end of every wave, and now and
    # then mid-wave - and the wave line shows through then. That gap shows the wave the enemies just seen
    # belong to, so every frame read with the panel up gets its wave from the next gap (wave_after), and
    # the gap before it is kept too (wave_before). It's closed again (one tap) only when something else
    # needs the screen: the barrage, the freebie, a floor step, a stats read - or
    # when a new run starts below wave 200.
    DEEP_MIN_WAVE = 200
    DEEP_REOPEN_S = 10.0       # after closing it for something else
    DEEP_YOURS_S = 120.0       # after you closed it yourself
    DEEP_EVERY = 5             # record on every 5th wave (the Snow King waves: every enemy type on them)

    def star_moving(self):
        """A star the tapper may want soon: a new track (under 3 looks) or one that has moved. (A
        track that sits still for several looks is a false find, and mustn't hold things up.)"""
        for tr in self.star_tracker.tracks:
            pts = tr["pts"]
            if len(pts) < 3 or abs(pts[-1][1] - pts[0][1]) + abs(pts[-1][2] - pts[0][2]) > 15:
                return True
        return False

    def deep_on(self):
        return (self.s.get("enemy_deep_on", False) and self.running and not self.dry_run
                and "--no-lock" not in sys.argv)

    def deep_busy(self, now, closing=False):
        """Something else needs the screen (or will in a moment) -> its name, or "" if nothing.
        closing: only what needs an open enemy panel out of the way."""
        for name, due in [("stats read", self.stats_due or getattr(self, "snow_due", False)
                           or getattr(self, "refinery_due", False)),
                          ("floor bomb", self.bomb_pending and self.bomber_active()),
                          ("floor step", self.step_pending),
                          ("a star", self.star_moving()),
                          ("fire all bombs", self.s.get("barrage_on", False) and now >= self.next_barrage - 5),
                          ("the freebie", self.s.get("freebie_on", True) and now >= self.next_freebie - 5)]:
            if due and not (closing and name in ("floor bomb", "a star")):
                return name
        return ""

    def deep_before_chores(self, now, top, L):
        """Called at the start of every tick: close our panel if something else needs the screen."""
        if not getattr(self, "deep_keep", False):
            return
        if self.corrupt:
            self.deep_view_t = now
        elif now - getattr(self, "deep_view_t", now) < 2:
            return       # one frame off: the pink field dims as a wave fades out (Dec 16: this dropped
            #             the reader every ~10 s, so most 5th waves got no pictures)
        else:
            # off the Fight view (another tab, a menu): it can't be closed from here. Stop wanting it;
            # enemy_ours stays set, so it's closed as soon as it's seen open again.
            self.deep_diag("stop: off the corruption view")
            self.deep_keep = False
            self.deep_flush(None)
            self.deep_hold = now + self.DEEP_REOPEN_S
            return
        wave = (getattr(self, "track", {}).get("corruption") or (None,))[0]
        # (a panel you opened is never closed by the helper, so chores don't stop it being read - Dec 16
        # stopping for stars and the freebie lost 20 waves; leaving the Fight view still does, above)
        # (the floor bomber and star taps don't either: the bomb menu is on the other side of the screen,
        # and closing the panel can take 4-10 s because it hides between enemies - Dec 18: that held up
        # the bombs for 7 s)
        busy = not getattr(self, "deep_adopted", False) and self.deep_busy(now, closing=True)
        reason = ("switched off" if not self.deep_on() else "busy" if busy
                  else "new run" if wave is not None and wave < self.DEEP_MIN_WAVE else None)
        if reason:
            if reason == "busy":
                reason = f"busy ({busy})"
            self.deep_diag(f"stop: {reason}")
            self.deep_close(top, L, now, self.DEEP_REOPEN_S)

    def deep_diag(self, what):
        """Why the deep reader started or stopped, to hits/deep_diag.txt (watch-only notes)."""
        try:
            wave = (getattr(self, "track", {}).get("corruption") or (None,))[0]
            with open(os.path.join(HITS, "deep_diag.txt"), "a", encoding="utf-8") as f:
                f.write(f"{datetime.datetime.now():%H:%M:%S.%f}"[:-4] + f" w{wave} {what}\n")
        except OSError:
            pass

    def deep_close(self, top, L, now, hold):
        self.deep_keep = False
        self.deep_flush(None)                                    # frames still waiting for a wave
        self.deep_hold = now + hold
        if getattr(self, "deep_adopted", False):
            return                                               # not ours to close: just stop reading
        closed = self.close_enemy_panel(top, L)
        if closed is None:
            return                          # a rainbow floor came up: bomb it first, close the panel later
        if not closed:
            self.enemy_close_fails = getattr(self, "enemy_close_fails", 0) + 1
            if self.enemy_close_fails >= 3:
                self.enemy_ours, self.enemy_close_fails = False, 0
                self.s["enemy_deep_on"] = False
                self.emit("needs_you", "The enemy panel won't close - please tap the enemy's health bar to close "
                                       "it. Deep enemy stats are switched off until you tick them again.")
            else:
                self.log("Deep enemy stats: the game didn't close the enemy panel - will try again.")
        else:
            self.enemy_close_fails = 0

    def deep_tick(self, now, top, img, L, hud_read):
        """Every tick on the corruption Fight view. -> True if it tapped (this tick is used up)."""
        w, _boss, name = hud_read
        keep = getattr(self, "deep_keep", False)
        if not keep:
            if not self.deep_on():
                return False
            track = getattr(self, "track", {}).get("corruption")
            if not track or track[0] < self.DEEP_MIN_WAVE:
                return False
            hp = hud.read_health(img, L, self.D)
            busy = self.deep_busy(now)
            if (enemy_stats.panel_open(img, L) and not self.touching and self.idle_for(now) >= 3
                    and not busy and now >= getattr(self, "deep_hold", 0)):
                # already open (you opened it, or it was left open): read it as it is - no tap, and the
                # helper won't close it either
                if self.deep_run != track[1]:
                    self.deep_run, self.deep_seen = track[1], set()
                self.deep_keep, self.deep_adopted = True, True
                self.deep_opened_t, self.deep_shown_t, self.deep_shut_t = now, now, None
                self.deep_frames, self.deep_pic_keys, self.deep_gap_wave = [], set(), None
                self.deep_segs, self.deep_blank_n = [], 0
                self.deep_diag("start: adopted an open panel")
                if getattr(self, "deep_adopt_run", None) != track[1]:          # once a run is enough
                    self.deep_adopt_run = track[1]
                    self.log(f"Deep enemy stats: the enemy panel is already open on wave {track[0]} - reading "
                             f"it (the helper won't close it).")
                return False
            why = ("you're using the game" if self.touching or self.idle_for(now) < 3
                   else "waiting a few seconds" if now < getattr(self, "deep_hold", 0)
                   else "no enemy name readable" if not name
                   else f"something else is due ({busy})" if busy
                   else "a panel is open" if enemy_stats.panel_open(img, L) or stats.panel_open(img, L)
                   else "your health is under 30%" if hp and hp[0] < 0.3 * hp[1]
                   else None)
            if why:
                # say why it's holding off (once a minute at most), so a stuck reason shows in the log
                if (now - getattr(self, "deep_why_t", 0) > 60
                        and why not in ("waiting a few seconds", "no enemy name readable")):
                    self.deep_why_t = now
                    self.log(f"Deep enemy stats: not opening the enemy panel yet on wave {track[0]} - {why}.")
                return False
            if self.deep_run != track[1]:
                self.deep_run, self.deep_seen = track[1], set()
            self.ptr.release()
            self.target = None
            x, y = L.pt(*enemy_stats.ENEMY_BAR)
            self.ptr.tap(x, y)
            self.deep_keep, self.enemy_ours, self.deep_adopted = True, True, False
            self.deep_opened_t, self.deep_shown_t, self.deep_shut_t = now, None, None
            self.deep_frames, self.deep_pic_keys, self.deep_gap_wave = [], set(), None
            self.deep_segs, self.deep_blank_n = [], 0
            self.log(f"Deep enemy stats: opened the enemy panel on wave {track[0]} (it stays open; the wave "
                     f"number shows between enemies).")
            return True
        # the panel is ours and should be up (or hidden between enemies)
        if enemy_stats.panel_open(img, L):
            self.deep_shown_t, self.deep_shut_t, self.deep_blank_n = now, None, 0
            self.deep_seg_shown = True                           # an enemy since the last gap
            g = getattr(self, "deep_gap_wave", None)
            if g is not None:
                g += len(getattr(self, "deep_segs", []))         # unread gaps since: a wave each
            if g is not None and g % self.DEEP_EVERY in (1, 2):
                return False             # these enemies belong to wave g+1 or g+2 (a gap read can be
                #                          missed), neither one recorded
            n2 = self.E.identify(img, L)
            vals, probs = enemy_stats.read_deep(img, L, self.EG, self.HD)
            if not n2:
                probs = ["name: unread"] + probs
            elif not probs:
                # within a run an enemy's max health and armor never go down: a read below what 3 frames
                # already agreed on this run is a misread (Dec 16: armor 123 read as "1")
                last = getattr(self, "deep_last", {}).get((self.deep_run, n2), {})
                for k in ("max_health", "armor"):
                    if k in last and int(vals[k]) < last[k]:
                        probs.append(f"{k}: {vals[k]} is below {last[k]} read earlier this run")
            # keep a picture only for the first frame of each distinct read (and each name's first failed
            # read) - those are the only ones that can be saved
            key = enemy_stats.deep_key(n2, vals) if not probs else ("failed", n2)
            pic = None
            if key not in self.deep_pic_keys:
                self.deep_pic_keys.add(key)
                pic = enemy_stats.crop(img, L)
            self.deep_frames.append((now, pic, n2, vals, probs))
            if len(self.deep_frames) > 600:                       # no gap seen for a long time
                self.deep_frames = self.deep_frames[-600:]
            return False
        tr = getattr(self, "track", {}).get("corruption")
        if tr:
            self.deep_tw = tr[0]                 # the tracker's last steady wave (blank while it changes)
            self.deep_build = tr[2]
        tw = getattr(self, "deep_tw", None)
        if w is not None and tw is not None and abs(w[0] - tw) > 2:
            w = None             # not the run's wave: a part-read line (Dec 16: wave 201 read as "1")
        if w is not None:                                        # a gap: the wave line shows through
            self.deep_blank_n = 0
            self.deep_flush(w[0])
            self.deep_gap_wave = w[0]
        elif not name:
            # a gap whose wave number didn't read (Dec 16: the gap after almost every Snow King wave):
            # still a boundary between waves. Its frames wait; the next gap that reads says their wave.
            self.deep_blank_n = getattr(self, "deep_blank_n", 0) + 1
            if self.deep_blank_n == 2 and getattr(self, "deep_seg_shown", False):
                # (counted even when this wave's frames were skipped: the count must match the waves)
                self.deep_seg_shown = False
                if not hasattr(self, "deep_segs"):
                    self.deep_segs = []
                self.deep_segs.append(self.deep_frames)
                self.deep_diag(f"unread gap after {getattr(self, 'deep_gap_wave', None)}: "
                               f"{len(self.deep_frames)} frames wait for the next wave number")
                self.deep_frames, self.deep_pic_keys = [], set()
        if name:                                                 # an enemy showing without the panel
            self.deep_shut_t = self.deep_shut_t or now
            if now - self.deep_shut_t > 1.0:
                # closed - by you (stay closed a while), by the game, or it never opened
                yours = self.idle_for(now) < 5
                self.deep_diag(f"stop: enemy {name} showing without the panel for 1 s (yours={yours})")
                self.deep_keep, self.enemy_ours = False, False
                self.deep_flush(None)
                self.deep_hold = now + (self.DEEP_YOURS_S if yours else self.DEEP_REOPEN_S)
                if self.deep_shown_t is None:
                    self.log("Deep enemy stats: the enemy panel didn't open - will try again shortly.")
                elif yours:
                    self.log("Deep enemy stats: you closed the enemy panel - leaving it closed for 2 minutes.")
        else:
            self.deep_shut_t = None
        return False

    def deep_flush(self, wave_after):
        """The frames read since the last gap belong to wave_after (None: unknown - dropped)."""
        segs = getattr(self, "deep_segs", []) + [getattr(self, "deep_frames", [])]
        if len(segs) > 1 and not segs[-1] and not getattr(self, "deep_seg_shown", False):
            segs = segs[:-1]     # no enemy since the last unread moment: it was this same gap, whose
            #                      first ticks didn't read (the fade) - not a wave of its own
        self.deep_frames, self.deep_segs, self.deep_pic_keys = [], [], set()
        self.deep_seg_shown = False
        g = getattr(self, "deep_gap_wave", None)
        for sg in [sg for sg in segs if sg]:
            names = collections.Counter(f[2] or "?" for f in sg)
            full = sum(1 for f in sg if not f[4])
            self.deep_diag(f"gap {g}->{wave_after} ({len(segs)} part(s)): {len(sg)} frames, {full} full, "
                           f"{dict(names)}")
        if not any(segs) or wave_after is None:
            return
        if g is None:
            # the first gap read since the reader started: it only fixes the starting wave (the run
            # tracker's wave can lag behind - Dec 16 the planner found rows a few waves off)
            self.deep_diag(f"dropped: no wave read before {wave_after} yet")
            return
        if wave_after == g:
            # a gap in the middle of a wave, then another showing the same number: all wave_after
            parts = [(sum(segs, []), wave_after, True)]
        elif wave_after - g == 1:
            # the next wave. An unread gap in between could be wave g's end (the part before it still
            # wave g) or a pause inside wave_after - only the part after the last one is certain.
            parts = [(segs[-1], wave_after, True)]
        elif len(segs) > 1 and wave_after - g == len(segs):
            # unread gaps in between, one per wave: part i is wave g+1+i - inferred, so not "sure"
            parts = [(sg, g + 1 + i, False) for i, sg in enumerate(segs)]
        else:
            self.deep_diag(f"dropped: {len(segs)} part(s) don't fit waves {g}->{wave_after}")
            return
        for frames, wave, sure in parts:
            if not frames or wave % self.DEEP_EVERY:
                continue
            try:
                self.deep_save(frames, g if sure else None, wave, sure)
            except Exception as e:
                self.log(f"Deep enemy stats: couldn't save ({e!r}).")

    def deep_remember(self, name, vals):
        """What 3+ agreeing frames showed for this enemy this run: later reads mustn't be lower."""
        if not hasattr(self, "deep_last"):
            self.deep_last = {}
        last = self.deep_last.setdefault((self.deep_run, name), {})
        for k in ("max_health", "armor"):
            last[k] = max(last.get(k, 0), int(vals[k]))

    def deep_save(self, frames, wave_before, wave_after, sure):
        """sure: the frames lie between two gaps whose wave numbers both read (wave_after - 1 or
        wave_after itself, then wave_after) - not placed across an unread gap."""
        track = getattr(self, "track", {}).get("corruption")
        run_id = self.deep_run
        build_id = track[2] if track else getattr(self, "deep_build", "")   # (blank while a wave changes)
        images_only = self.s.get("enemy_deep_images_only", True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        by_name = collections.defaultdict(list)
        for f in frames:
            by_name[f[2]].append(f)
        for name, fs in by_name.items():
            if not name or (wave_after, name) in self.deep_seen:
                continue
            groups = collections.defaultdict(list)
            for f in fs:
                if not f[4]:
                    groups[enemy_stats.deep_key(name, f[3])].append(f)
            best = max(groups.values(), key=len, default=[])
            tag = f"{stamp}_{run_id}_{wave_after}_{name.replace(' ', '')}"
            if len(best) >= 3:
                self.deep_remember(name, best[0][3])
            if images_only:
                # the reader's test step: one picture with a full read and one that failed, with what was read
                pick = [f for f in ([best[0]] if best else []) + [f for f in fs if f[4]][:1] if f[1] is not None]
                for i, (t2, pic, n2, vals, probs) in enumerate(pick):
                    fn = f"{tag}_f{i}.png"
                    enemy_stats.save_crop(pic, os.path.join(enemy_stats.DEEP_IMG, fn))
                    row = {"time": tracker._ts(t2), "run_id": run_id, "wave_before": wave_before or "",
                           "wave_after": wave_after, "opening": tag, "frame": i, "enemy": n2 or "",
                           "problems": "; ".join(probs), "image": fn}
                    row.update({k: vals.get(k, "") for k in ["max_health", "health_now"] + enemy_stats.DEEP_KEYS})
                    tracker._append(enemy_stats.DEEP_FRAMES, enemy_stats.FRAME_FIELDS, row)
                if pick:
                    self.deep_seen.add((wave_after, name))
                continue
            if len(best) < 3:
                continue                                         # maybe next time it's on screen longer
            t2, pic, n2, vals, _ = best[0]
            if pic is None:
                continue
            fn = f"{tag}.png"
            enemy_stats.save_crop(pic, os.path.join(enemy_stats.DEEP_IMG, fn))
            row = {"time": tracker._ts(t2), "run_id": run_id, "build_id": build_id,
                   "wave_before": wave_before or "", "wave_after": wave_after,
                   "wave_sure": int(sure), "enemy": name,
                   "is_boss": int(name in enemies.BOSSES), "frames_agreeing": len(best), "image": fn}
            row.update({k: vals[k] for k in ["max_health", "health_now"] + enemy_stats.DEEP_KEYS})
            tracker._append(enemy_stats.DEEP_CSV, enemy_stats.DEEP_FIELDS, row)
            self.deep_remember(name, vals)
            self.deep_seen.add((wave_after, name))
            if name in enemies.BOSSES:
                self.log(f"Deep enemy stats: Snow King on wave {wave_after} - max health {vals['max_health']}, "
                         f"attack {vals['attack_damage']}, armor {vals['armor']}.")

    def close_enemy_panel(self, top, L):
        """Close the enemy panel we opened. The game keeps it expanded for every new enemy until it's
        tapped shut, and it vanishes between enemies ("Path Clear") - which looks closed but isn't.
        So it only counts as closed when an enemy is showing without it. Taps at most 3 times, each
        followed by up to 2 s of waiting (tapping again while it's closing toggles it back open).
        Keeps watching the mine meanwhile (Dec 18: a floor cleared and the next one appeared unseen in
        here). -> True if closed, None if it stopped early for a rainbow floor that needs bombing."""
        x, y = L.pt(*enemy_stats.ENEMY_BAR)
        taps, end = 0, time.time() + 10
        while time.time() < end:
            img2 = ec.capture(top)
            if img2 is None:
                time.sleep(0.2)
                continue
            self.feed_floor(img2, L)
            if self.bomb_pending and self.bomber_active() and not self.touching:
                return None
            if enemy_stats.panel_open(img2, L):
                if taps >= 3:
                    return False
                self.ptr.tap(x, y)
                taps += 1
                for _ in range(10):
                    time.sleep(0.2)
                    img2 = ec.capture(top)
                    if img2 is not None:
                        self.feed_floor(img2, L)
                    if img2 is not None and not enemy_stats.panel_open(img2, L):
                        break
                continue
            if self.E.identify(img2, L):                       # an enemy is showing, panel shut
                self.enemy_ours = False
                return True
            time.sleep(0.2)                                    # between enemies: can't tell yet
        return False

    def read_stats(self, top, L):
        looks = []

        def once(img, L_, G):
            why = {}
            got = stats.read_once(img, L_, G, why=why)
            looks.append((got, why))
            return got
        res = self.read_panel(top, L, stats.HEALTH_BAR, stats.panel_open, once, stats.vote)
        self.stats_missing = stats.explain_missing(looks, res[0]) if res and res[0] else {}
        return res

    def read_seasonal(self, top, L):
        return self.read_panel(top, L, stats.SEASONAL_BAR, stats.seasonal_open, stats.read_seasonal_once,
                               stats.vote_seasonal)

    # ---------------------------------------------------------- collector
    def collect(self, now, top, hsv, L, visible):
        ec.DRY = self.dry_run
        if self.touching:
            self.ptr.release(); self.set_status("You're using the game - backing off"); return
        corrupt = getattr(self, "corrupt", False)
        if not visible and not corrupt:
            self.hidden_since = self.hidden_since or now
            self.ptr.release()
            if now - self.hidden_since > 2:
                self.set_status("Event playfield not visible (other tab open?)")
            return
        self.hidden_since = None
        self.set_status("Collecting" + (" in corruption mode" if corrupt else "") + (" (dry run)" if self.dry_run else ""))
        d = 22 * L.s
        all_ores = ec.find_ores(hsv, L, corrupt)
        # flakes: scanned every FLAKE_SCAN s, not every tick (a scan is ~65 ms of CPU, the biggest cost
        # of collecting; flakes drift slowly, so a tap lands at most ~0.15 s later than before)
        if self.s.get("collect_flakes", True) and now - getattr(self, "last_flake_scan", 0) >= self.FLAKE_SCAN:
            self.last_flake_scan = now
            self.flake_ignore = [(p, t) for p, t in self.flake_ignore if t > now]
            self.flake_hist = [(p, t) for p, t in self.flake_hist if now - t < 3]
            flakes = [f for f in ec.find_flakes(hsv, L, corrupt)
                      if not any(ec.near(f, p, 2 * d) for p, _ in self.flake_ignore)
                      and not any(ec.near(f, o, d) for o in all_ores)]
            if flakes:
                f = flakes[0]
                self.ptr.tap(*f)
                self.flake_hist.append((f, now))
                if sum(ec.near(f, p, 2 * d) for p, _ in self.flake_hist) >= 4:
                    self.flake_ignore.append((f, now + 6))
                return
        if not self.s.get("collect_ores", True):
            self.ptr.release(); self.target = None; return
        self.skip = [(p, t) for p, t in self.skip if t > now]
        ores = [o for o in all_ores if not any(ec.near(o, p, d) for p, _ in self.skip)]
        if self.target:
            match = next((o for o in ores if abs(o[0] - self.target[0]) <= d
                          and abs(o[1] - self.target[1]) <= 42 * L.s), None)
            self.missing = 0 if match else self.missing + 1
            if match is None and self.missing >= 4:
                self.target = None; self.ptr.release()
            elif match is not None and now - self.target_since > ec.ORE_TIMEOUT:
                self.log(f"An ore didn't finish in {ec.ORE_TIMEOUT}s - skipping it for {ec.ORE_SKIP}s.")
                self.skip.append((self.target, now + ec.ORE_SKIP))
                self.target = None; self.ptr.release()
        if not self.target and ores:
            self.target, self.target_since, self.missing = ores[0], now, 0
        if self.target:
            if self.ptr.down_at != self.target:
                self.ptr.press(*self.target)
            else:
                self.ptr.keepalive()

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
        if not self.s.get("bomber_on", False):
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
            self.floor_bombed = False                   # (no floor step: this one is a rainbow floor too)
            self.rb_last_alert = 0                      # its own floor: no waiting out the last one's alert
        # No trace of the stars while the rocks read fine is another floor for sure: two such looks are
        # enough (Dec 18: a plain floor between two rainbow ones was mined out in 0.8 s, so the 0.5 s of
        # misses weren't reached and the second one counted as the first).
        self.rb_plain = getattr(self, "rb_plain", 0) + 1 if not hit and score < 0.05 and rocks else 0
        if not hit and (self.rb_plain >= 2 or self.rb_misses >= 2 and now - self.rb_miss_since >= self.FLOOR_GONE):
            self.rb_armed, self.bomb_followups, self.floor_warned = True, 0, False
            if self.floor_bombed:                       # the floor we bombed is gone
                self.floor_bombed = False
                if self.s.get("bomber_on", False) and self.s.get("floor_step", "off") in ("up", "down"):
                    # not straight away: while the bombs are still flying the game ignores the arrows
                    self.step_pending = time.time() + self.STEP_DELAY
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

    def slow_checks(self, img, L, top, visible):
        self.gem_check(img, L)
        # resource bar (visible on every event tab): accept a reading only when two in a row agree.
        # (Corruption mode's purple coin and snowflake count as Coins and Snowflakes - see rb.ALIASES.)
        if True:
            unknown = []
            read = rb.read_bar(img, L, self.T, unknown=unknown)
            # accept a reading that covers most of the bar with at most 2 numbers unread (a digit at the
            # edge of matching, or a snowflake drifting over one, mustn't hold up all the others)
            # (more may be unread as long as coins and snowflakes are fine and half the bar is: on Dec 18
            # three bar counts stopped matching and coins went unlogged with them. Unread ones are left out)
            got = dict(read or [])
            n_bad = sum(v is None for v in got.values())
            if (read and (n_bad <= 2 or (n_bad <= len(read) // 2 and got.get("gems") is not None
                                         and got.get("snowflakes") is not None))
                    and len({k for k, _ in read}) == len(read)       # one icon taken for another: not trusted
                    and len(read) >= 0.8 * self.max_seen):
                x0, y0, x1, y1 = L.box((1050, 155, 1490, 203))
                self.bar_ring.append((time.time(), dict(read), img[max(0, y0):y1, max(0, x0):x1].copy()))
                snap = tuple(k for k, _ in read)
                if self.bar_reads and tuple(self.bar_reads[-1]) != snap:
                    self.bar_reads.clear()               # the bar's resources changed: start over
                self.bar_reads.append(dict(read))
                if len(self.bar_reads) >= 3:
                    # each value is the middle of the last 3-5 readings (~1 s apart): a digit
                    # misread for a moment (a drifting snowflake over the bar...) never gets through
                    # a resource needs 3+ good reads among them; one that doesn't is left out this time
                    med = {}
                    for k in snap:
                        vs = sorted(r[k] for r in self.bar_reads if r.get(k) is not None)
                        if len(vs) >= 3:
                            med[k] = vs[len(vs) // 2]
                    self.max_seen = max(self.max_seen, len(read))
                    self.emit("resources", med, time.time())
            # a new resource icon is learned only after it's been seen 5 reads in a row
            if len(unknown) == 1:
                ic = unknown[0]
                if self.cand is not None and float(np.abs(ic - self.cand[0]).mean()) < 30:
                    self.cand = (ic, self.cand[1] + 1)
                else:
                    self.cand = (ic, 1)
                if self.cand[1] >= 5:
                    key = rb.new_icon_key(self.T)
                    self.T.save_icon(key, ic)
                    self.s["names"][key] = "New resource"
                    self.cand = None
                    self.log("Found a new resource icon - right-click 'New resource' to rename it.")
                    self.emit("new_icon", key)
            else:
                self.cand = None
        # (the old "drone toggle should be ..." label check is gone: the drone-pause button's
        # colour now switches the floor bomber - see read_drone_button)


# ============================================================== UI
BG, CARD, FG, MUTED, ACCENT, GOOD, WARN = "#1e1f24", "#2a2c33", "#e8e8ea", "#9a9ca5", "#7cc4ff", "#7ddc8a", "#ffb35c"
TILE = "#33363e"                                       # Runs page tiles
STRIPES, LINE = ("#2a2c33", "#33363e"), "#454955"     # resource table row fills + row lines
WARN_BG = "#5a3a12"                                    # notification bar when there's a warning


class App:
    def __init__(self, root):
        self.root = root
        self.s = load_settings()
        # one-time fresh start for corruption mode's snowflake upgrades (they restart at 0 there too):
        # the old levels are kept in settings as "snow_levels_before_corruption"
        self._snow_reset = None
        if not TESTING and "snow_levels_before_corruption" not in self.s:
            self._snow_reset = list(self.s.get("snow_levels", [0] * 7))
            self.s["snow_levels_before_corruption"] = self._snow_reset
            self.s["snow_levels"] = [0] * 7
            save_settings(self.s)
        self.engine = Engine(self.s)
        self.rows = {}                  # key -> widgets
        self.order = []                 # bar order
        self.values = {}                # key -> current value
        self.history = collections.defaultdict(collections.deque)   # key -> [(t, value)]
        self.session_gain = collections.defaultdict(int)
        self.reached = set()
        self.icons = {}
        self._archived = tracker.fresh_start_archive()     # one-time: old data -> data/archive_before_corruption
        self.tracker = tracker.RunTracker()                # corruption mode: the main record from now on
        # normal mode (if you ever go back): added to the archive, never mixed into corruption's data
        self.ntracker = tracker.RunTracker(runs_csv=tracker.N_RUNS_CSV, waves_csv=tracker.N_WAVES_CSV)
        self.ntracker.build_id = "normal"
        self.runs_rows = tracker.load(tracker.RUNS_CSV)
        self.wave_rows = tracker.load(tracker.WAVES_CSV)
        self.builds = tracker.load(tracker.BUILDS_CSV)
        # changes the stats panel can't show (e.g. a boon with "-1 Enemy Attack Damage"), marked by hand
        self.marks = {str(m["build_id"]): m["note"] for m in tracker.load(MARKS_CSV)}
        self.cur_build = self.builds[-1] if self.builds else None
        self.tracker.build_id = self.cur_build["build_id"] if self.cur_build else ""
        self.stats_read_at = None
        self.plan = None                 # (current rate, rows) from the snowflake planner
        self.plan_gen = 0
        self.plan_q = queue.Queue()
        self.afford_alerted = None       # (track, level) we already chimed for
        self.pet_levels = self.s.get("pet_levels")          # confirmed [Jingle Bug, Coal Sprite]
        self.pet_pending = (None, 0)                         # (reading, times seen in a row)
        self._build()
        self.engine.start()
        self.root.after(150, self.poll)
        self.log("Obelisk Helper started. Press Start (or F8) to begin collecting.")
        if self._snow_reset is not None:
            self.log("Fresh start for corruption mode: snowflake upgrade levels set to 0 (the old ones, "
                     f"{self._snow_reset}, are kept in settings as snow_levels_before_corruption).")
        if self._archived:
            self.log("Fresh start for corruption mode: moved your earlier data (" + ", ".join(self._archived) +
                     ") to data/archive_before_corruption. Nothing was deleted. Your stats will be read "
                     "shortly to log the first corruption build.")
        # Collect from the start (it still backs off for a few seconds whenever you click the game).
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

        # --- top: status + controls
        top = ttk.Frame(outer)
        top.pack(fill="x")
        self.start_btn = ttk.Button(top, text="▶  Start collecting", style="Big.TButton", command=self.toggle_running)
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
        self.read_btn = ttk.Button(self.notice, text="Read stats now", command=self.read_stats_now)
        self.read_btn.pack(side="right", pady=4)
        ttk.Button(self.notice, text="Read snowflake upgrades", command=self.read_snow_now).pack(
            side="right", padx=(0, 4), pady=4)
        ttk.Button(self.notice, text="Read refinery upgrades", command=self.read_refinery_now).pack(
            side="right", padx=(0, 4), pady=4)
        ttk.Button(self.notice, text="Mark a change…", command=self.mark_change).pack(side="right", padx=(0, 4), pady=4)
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
        self.drop_watch = {}                          # resource -> (value before the drop, readings since)
        self.drops = {}                               # resource -> total drop, for the warning text

        st.configure("TNotebook", background=BG, borderwidth=0)
        st.configure("TNotebook.Tab", background=BG, foreground=MUTED, padding=(14, 5), font=("Segoe UI Semibold", 10))
        st.map("TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", FG)])
        nb = ttk.Notebook(outer)
        nb.pack(fill="both", expand=True, pady=(10, 0))
        self.nb = nb
        body = ttk.Frame(nb, padding=(0, 8))
        runs_tab = ttk.Frame(nb, padding=(0, 8))
        nb.add(body, text="Collector")
        ctl = ttk.Frame(nb, padding=(0, 8))
        nb.add(ctl, text="Controls")
        self.ctl_tab = ctl
        stats_tab = ttk.Frame(nb, padding=(0, 8))
        nb.add(runs_tab, text="Runs")
        self.runs_tab = runs_tab
        nb.add(stats_tab, text="Stats")
        up_tab = ttk.Frame(nb, padding=(0, 8))
        nb.add(up_tab, text="Upgrades")
        self._build_runs(runs_tab)
        self._build_stats(stats_tab)
        self._build_upgrades(up_tab)
        en_tab = ttk.Frame(nb, padding=(0, 8))
        nb.add(en_tab, text="Enemies")
        self.en_tab = en_tab
        self._build_enemies(en_tab)
        nb.bind("<<NotebookTabChanged>>", lambda e: self.enemies_refresh())
        nb.bind("<<NotebookTabChanged>>", lambda e: self.runs_shown(), add="+")
        if "--show-runs" in sys.argv:
            nb.select(runs_tab)
        if "--show-stats" in sys.argv:
            nb.select(stats_tab)
        if "--show-upgrades" in sys.argv:
            nb.select(up_tab)
        if "--show-controls" in sys.argv:
            nb.select(ctl)



        # --- resources
        ttk.Label(body, text="Event resources", style="Head.TLabel").pack(anchor="w", pady=(14, 4))
        # striped table: a thin line colour shows through a 1 px gap under every row
        st.configure("Lines.TFrame", background=LINE)
        for i, bg in enumerate(STRIPES):
            st.configure(f"Row{i}.TLabel", background=bg, foreground=FG)
            st.configure(f"Row{i}m.TLabel", background=bg, foreground=MUTED, font=("Segoe UI", 9))
            st.configure(f"Row{i}.TFrame", background=bg)
        self.res = ttk.Frame(body, style="Lines.TFrame", padding=(0, 0, 0, 0))
        self.res.pack(fill="x")
        self.res.columnconfigure(6, weight=1)          # stripes run the full width
        ttk.Frame(self.res, style="Row0.TFrame").grid(row=0, column=0, columnspan=7, sticky="nsew", pady=(0, 1))
        for c, (txt, w) in enumerate([("", 3), ("Resource", 14), ("Count", 9), ("This session", 11),
                                      ("Per hour", 9), ("Milestone", 10), ("", 18)]):
            ttk.Label(self.res, text=txt, style="Row0m.TLabel", width=w).grid(row=0, column=c, sticky="w",
                                                                                padx=4, pady=(3, 4))
        self.res_hint = ttk.Label(self.res, text="Waiting for the event's resource bar…", style="Row1m.TLabel")
        self.res_hint.grid(row=1, column=0, columnspan=7, sticky="ew", padx=0, pady=0, ipady=4)
        ttk.Label(body, text="Set a milestone and you'll get a chime when the count reaches it. "
                              "Right-click a name to rename it. Bars have no per-hour rate: they only "
                              "craft while you run the Refinery.", foreground=MUTED, background=BG, wraplength=700,
                  justify="left",
                  font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 0))

        head = self.section(ctl, "Collecting", "collecting", pady=(4, 4))
        opts = ttk.Frame(ctl, style="Card.TFrame", padding=(10, 6))
        opts.pack(fill="x")
        self.fold(head, opts)
        self.v_flakes = tk.BooleanVar(value=self.s.get("collect_flakes", True))
        self.v_ores = tk.BooleanVar(value=self.s.get("collect_ores", True))
        self.v_dry = tk.BooleanVar(value=False)
        ttk.Checkbutton(opts, text="Snowflakes", variable=self.v_flakes, command=self.opts_changed).pack(side="left")
        ttk.Checkbutton(opts, text="Ores", variable=self.v_ores, command=self.opts_changed).pack(side="left", padx=12)
        ttk.Checkbutton(opts, text="Dry run (detect only, no clicks)", variable=self.v_dry,
                        command=self.opts_changed).pack(side="left")
        self.v_obs = tk.BooleanVar(value=self.s.get("obs_autostart", True))
        ttk.Checkbutton(opts, text="Start OBS's replay buffer with the helper (F9 saves both replays)",
                        variable=self.v_obs, command=self.opts_changed).pack(side="left", padx=12)

        # --- shooting stars (base mining screen)
        head = self.section(ctl, "Shooting stars", "stars")
        stf = ttk.Frame(ctl, style="Card.TFrame", padding=(10, 8))
        stf.pack(fill="x")
        self.fold(head, stf)
        self.v_stars = tk.BooleanVar(value=self.s.get("stars_on", False))
        ttk.Checkbutton(stf, text="Tap shooting stars on the mining screen", variable=self.v_stars,
                        command=self.opts_changed).grid(row=0, column=0, sticky="w")
        self.stars_lbl = ttk.Label(stf, text="", style="Muted.TLabel")
        self.stars_lbl.grid(row=0, column=1, sticky="w", padx=(18, 0))
        self.v_sfarm = tk.BooleanVar(value=self.s.get("star_farm_on", False))
        names = chores.star_names()
        self.v_sname = tk.StringVar(value=self.s.get("star_farm") or (names[-1] if names else ""))
        fr = ttk.Frame(stf, style="Card.TFrame")
        fr.grid(row=2, column=0, columnspan=3, sticky="w", pady=(10, 0))
        ttk.Checkbutton(fr, text="Star farming: keep the game on the floor where", variable=self.v_sfarm,
                        command=self.opts_changed).pack(side="left")
        cb = ttk.Combobox(fr, textvariable=self.v_sname, values=names, state="readonly", width=10)
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self.opts_changed())
        tk.Label(fr, text="stars spawn", bg=CARD, fg=FG).pack(side="left")
        tk.Label(stf, text="Every 10 s (and just after each :00 and :30) it looks for the telescope badge at the "
                           "mining screen's left edge. If it's gone or shows another star, it travels there once "
                           "you're away: X button, Stargazing, Stars page, the star's red up-arrow, back to Fight. "
                           "While star farming is on, it overrules Farm Contracts and the floor bomber's up/down "
                           "step: those are skipped (the bomber still bombs). Turn star farming off and they carry on "
                           "as before.",
                 bg=CARD, fg=MUTED, font=("Segoe UI", 9), justify="left", anchor="w", wraplength=780
                 ).grid(row=3, column=0, columnspan=3, sticky="w", pady=(4, 0))
        tk.Label(stf, text="Works while the collector runs, even while you're using the game: one quick tap per "
                           "star, aimed a little ahead of it, never on the game's buttons or panels. A star is only "
                           "tapped once it has drifted steadily for a moment. A picture of each one goes in hits/.",
                 bg=CARD, fg=MUTED, font=("Segoe UI", 9), justify="left", anchor="w", wraplength=780
                 ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))

        # --- rainbow
        head = self.section(ctl, "Floor spotter & bomber", "bomber")
        rbf = ttk.Frame(ctl, style="Card.TFrame", padding=(10, 8))
        rbf.pack(fill="x")
        self.fold(head, rbf)
        self.v_ping = tk.BooleanVar(value=self.s.get("rainbow_ping", True))
        ttk.Checkbutton(rbf, text="Ping on rainbow floors", variable=self.v_ping,
                        command=self.opts_changed).grid(row=0, column=0, sticky="w")
        self.v_mode = tk.StringVar(value="Don't check")   # the old drone-setting check: retired
        self.v_bdrone = tk.BooleanVar(value=self.s.get("bomb_by_drones", True))
        ttk.Checkbutton(rbf, text="Auto-bomb only while the game's drone-pause button is green",
                        variable=self.v_bdrone, command=self.bomber_changed).grid(
            row=0, column=1, columnspan=2, sticky="w", padx=(24, 0))
        self.toggle_lbl = ttk.Label(rbf, text="", style="Muted.TLabel")
        self.toggle_lbl.grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))
        rbf.columnconfigure(3, weight=1)
        bf = ttk.Frame(rbf, style="Card.TFrame")
        bf.grid(row=2, column=0, columnspan=4, sticky="w", pady=(10, 0))
        self.v_bomber = tk.BooleanVar(value=self.s.get("bomber_on", False))
        ttk.Checkbutton(bf, text="Auto-bomb spotted floors, firing:", variable=self.v_bomber,
                        command=self.bomber_changed).pack(side="left")
        # Transmuter, then Plenty, then Infinity Bombs x N - kept in settings as the ordered bomb_seq
        seq = self.s.get("bomb_seq", ["transmuter", "plenty"])
        self.v_b_trans = tk.BooleanVar(value="transmuter" in seq)
        self.v_b_plenty = tk.BooleanVar(value="plenty" in seq)
        self.v_b_inf = tk.BooleanVar(value="purple" in seq)
        self.v_b_inf_n = tk.StringVar(value=str(max(1, seq.count("purple") or int(self.s.get("bomb_inf_n", 1)))))
        for text, var in (("Transmuter Bomb", self.v_b_trans), ("Bomb of Plenty", self.v_b_plenty),
                          ("Infinity Bomb", self.v_b_inf)):
            ttk.Checkbutton(bf, text=text, variable=var, command=self.bomber_changed).pack(side="left", padx=(10, 0))
        ttk.Label(bf, text="x", style="Card.TLabel").pack(side="left", padx=4)
        sp = ttk.Spinbox(bf, from_=1, to=20, width=3, textvariable=self.v_b_inf_n, command=self.bomber_changed)
        sp.pack(side="left")
        sp.bind("<FocusOut>", lambda e: self.bomber_changed())
        sp.bind("<Return>", lambda e: self.bomber_changed())
        ff = ttk.Frame(rbf, style="Card.TFrame")
        ff.grid(row=3, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Label(ff, text="If the floor is still there", style="Card.TLabel").pack(side="left", padx=(22, 4))
        self.v_fu_s = tk.StringVar(value=str(int(float(self.s.get("bomb_followup_s", 12)))))
        sp = ttk.Spinbox(ff, from_=5, to=60, width=4, textvariable=self.v_fu_s, command=self.bomber_changed)
        sp.pack(side="left")
        sp.bind("<FocusOut>", lambda e: self.bomber_changed())
        ttk.Label(ff, text="s after bombing, follow up with", style="Card.TLabel").pack(side="left", padx=4)
        fu = self.s.get("bomb_followup", "purple")
        self.v_fu = tk.StringVar(value=bombs.FLOOR_CHOICES.get(fu, "(the same bombs)"))
        cb = ttk.Combobox(ff, textvariable=self.v_fu, state="readonly", width=16,
                          values=["(the same bombs)"] + list(bombs.FLOOR_CHOICES.values()))
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self.bomber_changed())
        ttk.Label(ff, text="(up to 3 times)", style="Muted.TLabel").pack(side="left", padx=6)
        sf = ttk.Frame(rbf, style="Card.TFrame")
        sf.grid(row=4, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Label(sf, text="When a bombed floor clears,", style="Card.TLabel").pack(side="left", padx=(22, 4))
        self.v_step = tk.StringVar(value=dict(FLOOR_STEPS).get(self.s.get("floor_step", "off")))
        cb = ttk.Combobox(sf, textvariable=self.v_step, state="readonly", width=16,
                          values=[t for _, t in FLOOR_STEPS])
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self.bomber_changed())
        ttk.Label(sf, text="(taps the mine's up/down arrow once)", style="Muted.TLabel").pack(side="left", padx=6)
        self.v_contracts = tk.BooleanVar(value=self.s.get("farm_contracts", False))
        ttk.Checkbutton(rbf, text="Farm Contracts after bombing: tap the Contracts shortcut, its up-arrow once, "
                                  "then Event and Fight", variable=self.v_contracts,
                        command=self.bomber_changed).grid(row=5, column=0, columnspan=4, sticky="w", pady=(6, 0))
        tk.Label(rbf, text="Needs the floor ping on. Opens the bomb menu if it's closed, selects each bomb "
                           "(checked by its yellow frame) and presses Fire once (single fire, the rabbit). "
                           "\"All Basic Bombs\" instead switches the Basic Bomb to Fire All, presses Fire All and "
                           "confirms the orange button, then switches back to the rabbit. Waits while you're clicking the game.",
                 bg=CARD, fg=MUTED, font=("Segoe UI", 9), justify="left", anchor="w", wraplength=780
                 ).grid(row=6, column=0, columnspan=4, sticky="w", pady=(6, 0))

        # --- chores done while you're away from the game
        head = self.section(ctl, "While you're away", "away")
        ch = ttk.Frame(ctl, style="Card.TFrame", padding=(10, 8))
        ch.pack(fill="x")
        self.fold(head, ch)
        ch.columnconfigure(3, weight=1)
        self.v_ret = tk.BooleanVar(value=self.s.get("idle_return_on", True))
        self.v_idle = tk.StringVar(value=str(self.s.get("idle_return_s", 90)))
        self.v_bug = tk.BooleanVar(value=self.s.get("lootbug_on", True))
        self.v_free = tk.BooleanVar(value=self.s.get("freebie_on", True))
        self.v_every = tk.StringVar(value=str(self.s.get("freebie_every_min", 50)))
        tk.Label(ch, text="You count as away once you haven't clicked the game for", bg=CARD, fg=FG
                 ).grid(row=0, column=0, columnspan=2, sticky="w")
        sp = ttk.Spinbox(ch, from_=15, to=3600, increment=15, width=6, textvariable=self.v_idle,
                         command=self.chores_changed)
        sp.grid(row=0, column=2, sticky="w", padx=6)
        sp.bind("<FocusOut>", lambda e: self.chores_changed())
        tk.Label(ch, text="seconds", bg=CARD, fg=FG).grid(row=0, column=3, sticky="w")
        ttk.Checkbutton(ch, text="Switch the game back to the event's Fight view (Event button, then Fight)",
                        variable=self.v_ret, command=self.chores_changed).grid(row=1, column=0, columnspan=4,
                                                                               sticky="w", pady=(6, 0))
        self.v_bugbuy = tk.BooleanVar(value=self.s.get("lootbug_buy", True))
        lbf = ttk.Frame(ch, style="Card.TFrame")
        lbf.grid(row=2, column=0, columnspan=4, sticky="w", pady=(4, 0))
        ttk.Checkbutton(lbf, text="Loot lootbugs in the mine and close their popup", variable=self.v_bug,
                        command=self.chores_changed).pack(side="left")
        ttk.Checkbutton(lbf, text="and Buy All of Game Speed 2x and Bomb Recharge 10x (nothing else)",
                        variable=self.v_bugbuy, command=self.chores_changed).pack(side="left", padx=(12, 0))
        fr = ttk.Frame(ch, style="Card.TFrame")
        fr.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        ttk.Checkbutton(fr, text="Claim the Store's Freebie Pack every", variable=self.v_free,
                        command=self.chores_changed).pack(side="left")
        sp2 = ttk.Spinbox(fr, from_=10, to=600, increment=5, width=5, textvariable=self.v_every,
                          command=self.chores_changed)
        sp2.pack(side="left", padx=6)
        sp2.bind("<FocusOut>", lambda e: self.chores_changed())
        tk.Label(fr, text="minutes", bg=CARD, fg=FG).pack(side="left")
        ttk.Button(fr, text="Claim now", command=self.claim_now).pack(side="right")
        self.v_barr = tk.BooleanVar(value=self.s.get("barrage_on", False))
        self.v_barr_every = tk.StringVar(value=str(self.s.get("barrage_every_min", 10)))
        brf = ttk.Frame(ch, style="Card.TFrame")
        brf.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        ttk.Checkbutton(brf, text="Fire all Infinity, D20, Battery, Cherry and Gem Bombs every", variable=self.v_barr,
                        command=self.chores_changed).pack(side="left")
        sp3 = ttk.Spinbox(brf, from_=1, to=600, increment=1, width=5, textvariable=self.v_barr_every,
                          command=self.chores_changed)
        sp3.pack(side="left", padx=6)
        sp3.bind("<FocusOut>", lambda e: self.chores_changed())
        tk.Label(brf, text="minutes", bg=CARD, fg=FG).pack(side="left")
        ttk.Button(brf, text="Fire now", command=self.barrage_now).pack(side="right")
        self.v_enemy = tk.BooleanVar(value=self.s.get("enemy_stats_on", True))
        ttk.Checkbutton(ch, text="Collect enemy data: open the enemy panel to record stats into "
                                 "data/enemy_stats.csv, and note enemy names in the wave log. "
                                 "Untick when you just want resources collected.", variable=self.v_enemy,
                        command=self.chores_changed).grid(row=5, column=0, columnspan=4, sticky="w", pady=(4, 0))
        self.v_deep = tk.BooleanVar(value=self.s.get("enemy_deep_on", False))
        self.v_deep_img = tk.BooleanVar(value=self.s.get("enemy_deep_images_only", True))
        dpf = ttk.Frame(ch, style="Card.TFrame")
        dpf.grid(row=6, column=0, columnspan=4, sticky="w", pady=(4, 0))
        ttk.Checkbutton(dpf, text="Record deep enemy stats (waves 200+, about every 5-10 waves, one tap on the "
                                  "enemy's health bar and one to close it)", variable=self.v_deep,
                        command=self.chores_changed).pack(anchor="w")
        ttk.Checkbutton(dpf, text="Pictures only, no data rows (the reader's test step: data/enemy_deep_img)",
                        variable=self.v_deep_img, command=self.chores_changed).pack(anchor="w", padx=(20, 0))
        self.v_keep = tk.BooleanVar(value=self.s.get("keep_game_open", False))
        ttk.Checkbutton(ch, text="Keep the game open (for a computer left running on its own): once nobody has "
                                 "used the computer for the time above, start the game through Google Play Games "
                                 "if it's been closed for 2 minutes, and un-minimise it", variable=self.v_keep,
                        command=self.chores_changed).grid(row=8, column=0, columnspan=4, sticky="w", pady=(4, 0))
        self.chore_lbl = tk.Label(ch, text="", bg=CARD, fg=MUTED, font=("Segoe UI", 9), anchor="w", justify="left")
        self.chore_lbl.grid(row=9, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.wrap_to(ch, self.chore_lbl, 300, 30)
        self.chore_info()

        # --- Windows notifications (each kind off until you switch it on)
        head = self.section(ctl, "Windows notifications", "notifications")
        nf = ttk.Frame(ctl, style="Card.TFrame", padding=(10, 8))
        nf.pack(fill="x")
        self.fold(head, nf)
        nf.columnconfigure(0, weight=1)
        self.v_notify = {}
        for i, (kind, label) in enumerate(notify.KINDS):
            v = tk.BooleanVar(value=notify.enabled(self.s, kind))
            ttk.Checkbutton(nf, text=label, variable=v, command=self.notify_changed).grid(
                row=i, column=0, sticky="w", pady=(0 if i == 0 else 3, 0))
            self.v_notify[kind] = v
        ttk.Button(nf, text="Send a test", command=lambda: notify.send(
            "Obelisk Helper", "Test notification - this is how they'll look.")).grid(row=0, column=1, rowspan=2, sticky="ne")
        tk.Label(nf, text="They pop up in the corner of the screen and stay in the notification centre, so you "
                          "see them when you come back. They're silent: the helper's chimes are unchanged.",
                 bg=CARD, fg=MUTED, font=("Segoe UI", 9), justify="left", anchor="w", wraplength=600
                 ).grid(row=len(notify.KINDS), column=0, columnspan=2, sticky="w", pady=(6, 0))

        # --- chimes: a sound per trigger
        ch_h = self.section(ctl, "Chimes", "chimes")
        ttk.Label(ch_h, text="   ▶ plays it · Off still flashes the taskbar and logs it",
                  style="Muted.TLabel").pack(side="left")
        cf = ttk.Frame(ctl, style="Card.TFrame", padding=(10, 8))
        cf.pack(fill="x")
        self.fold(ch_h, cf)
        self.v_chime = {}
        half = (len(CHIMES) + 1) // 2
        for i, (key, label, _) in enumerate(CHIMES):
            row, c = i % half, 3 * (i // half)
            tk.Label(cf, text=label, bg=CARD, fg=FG, anchor="w", font=("Segoe UI", 9)).grid(
                row=row, column=c, sticky="w", pady=2, padx=(14 if c else 0, 0))
            v = tk.StringVar(value=self.chime_sound(key))
            cb = ttk.Combobox(cf, textvariable=v, values=list(SOUNDS), state="readonly", width=19)
            cb.grid(row=row, column=c + 1, sticky="w", padx=4, pady=2)
            cb.bind("<<ComboboxSelected>>", lambda e, k=key: self.chimes_changed(k))
            ttk.Button(cf, text="▶", width=2, command=lambda v=v: play_sound(v.get())).grid(row=row, column=c + 2, pady=2)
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

    # ---------------------------------------------------------- runs tab
    # ---------------------------------------------------------- enemies
    EN_BANDS = {"Waves 30 and up": (30, 999), "Waves 20 and up": (20, 999), "Waves 10-19": (10, 19),
                "All waves": (1, 999)}

    def _build_enemies(self, tab):
        top = ttk.Frame(tab)
        top.pack(fill="x")
        ttk.Label(top, text="What each enemy costs you", style="Head.TLabel").pack(side="left")
        self.v_enband = tk.StringVar(value="Waves 20 and up")
        cb = ttk.Combobox(top, textvariable=self.v_enband, values=list(self.EN_BANDS), state="readonly", width=18)
        cb.pack(side="left", padx=10)
        cb.bind("<<ComboboxSelected>>", lambda e: self.enemies_refresh())
        cols = [("enemy", "Enemy", 110, "w"), ("waves", "Waves with it", 100, "e"), ("share", "How often", 80, "e"),
                ("lost", "Avg HP lost", 110, "e"), ("extra", "Extra vs. without it", 150, "e"),
                ("deaths", "Runs it ended", 110, "e")]
        st = ttk.Style()
        st.configure("En.Treeview", background=CARD, fieldbackground=CARD, foreground=FG, rowheight=26,
                     font=("Segoe UI", 10), borderwidth=0)
        st.configure("En.Treeview.Heading", background=BG, foreground=MUTED, font=("Segoe UI Semibold", 9))
        self.en_tree = ttk.Treeview(tab, columns=[c[0] for c in cols], show="headings", height=8, style="En.Treeview")
        for key, title, w, anchor in cols:
            self.en_tree.heading(key, text=title, anchor=anchor)
            self.en_tree.column(key, width=w, anchor=anchor, stretch=key == "enemy")
        self.en_tree.tag_configure("bad", foreground=WARN)
        self.en_tree.tag_configure("few", foreground=MUTED)
        self.en_tree.pack(fill="x", pady=(8, 0))
        self.en_note = tk.Label(tab, text="", bg=BG, fg=MUTED, anchor="w", justify="left", font=("Segoe UI", 9),
                                wraplength=700)
        self.en_note.pack(anchor="w", fill="x", pady=(8, 0))
        self.wrap_to(tab, self.en_note, 300, 10)

    def enemies_refresh(self):
        if self.nb.select() != str(self.en_tab):
            return
        lo, hi = self.EN_BANDS.get(self.v_enband.get(), (1, 999))
        res, n = enemies.summarize(self.wave_rows, self.runs_rows, lo, hi)
        t = self.en_tree
        t.delete(*t.get_children())
        for d in res:
            few = d["pairs"] < 10
            ex = "-" if d["extra"] is None else f"{d['extra']:+.0f} HP"
            t.insert("", "end", values=(d["enemy"], d["waves"], f"{100 * d['share']:.0f}%",
                                        "-" if d["avg_lost"] is None else f"{d['avg_lost']:.0f} HP",
                                        ex + (" (few)" if few and d["extra"] is not None else ""), d["deaths"]),
                     tags=("few",) if few else ("bad",) if (d["extra"] or 0) > 20 else ())
        bosses = sum(1 for r in self.runs_rows if r.get("killed_by") in enemies.BOSSES
                     and lo <= int(r.get("end_wave") or 0) <= hi)
        if not n:
            txt = ("No waves with enemy names recorded yet. The helper reads the enemy's name (the box next to "
                   "yours) during each wave; this fills in as you play.")
        else:
            txt = (f"{n:,} normal waves with enemy names. 'HP lost' is your health when the wave before ended minus "
                   f"when this one ended, so regen during the wave counts in. 'Extra' compares waves of the same "
                   f"number with and without that enemy, so later, harder waves don't skew it. A wave has several "
                   f"enemies, so some of each enemy's number is really the others'. Boss waves are left out"
                   + (f"; the boss ended {bosses} run{'s' if bosses != 1 else ''}." if bosses else "."))
        self.en_note.configure(text=txt)

    def _build_runs(self, tab):
        live = tk.Frame(tab, bg=CARD, padx=12, pady=10)
        live.pack(fill="x")
        # headline: the wave in big type, a health bar next to it
        head = tk.Frame(live, bg=CARD)
        head.pack(fill="x")
        self.run_wave = tk.Label(head, text="Wave –", bg=CARD, fg=FG, font=("Segoe UI Semibold", 26))
        self.run_wave.pack(side="left")
        right = tk.Frame(head, bg=CARD)
        right.pack(side="left", fill="x", expand=True, padx=(16, 0))
        self.run_hpbar = tk.Canvas(right, height=28, bg="#1b1c21", highlightthickness=0)
        self.run_hpbar.pack(fill="x", pady=(6, 2))
        self.run_hpbar.bind("<Configure>", lambda e: self.draw_hpbar())
        self.run_live = tk.Label(right, text="Waiting for the event playfield…", bg=CARD, fg=MUTED,
                                 font=("Segoe UI", 10), anchor="w")
        self.run_live.pack(fill="x")
        # tiles: each number always in the same place
        grid = tk.Frame(live, bg=CARD)
        grid.pack(fill="x", pady=(10, 0))
        self.tiles = {}
        for i, (key, cap) in enumerate([("time", "Run time"), ("last", "Last wave finished"),
                                        ("vs", "Healthier than the selected runs"), ("end", "Expected end"),
                                        ("past", "Selected runs that got past it"),
                                        ("alike", "Runs this healthy there ended on")]):
            f = tk.Frame(grid, bg=TILE, padx=10, pady=4)
            f.grid(row=i // 3, column=i % 3, sticky="nsew", padx=(0 if i % 3 == 0 else 6, 0), pady=(0, 6))
            grid.columnconfigure(i % 3, weight=1, uniform="tile")
            tk.Label(f, text=cap, bg=TILE, fg=MUTED, font=("Segoe UI", 9), anchor="w").pack(fill="x")
            v = tk.Label(f, text="–", bg=TILE, fg=FG, font=("Segoe UI Semibold", 17), anchor="w")
            v.pack(fill="x")
            s = tk.Label(f, text="", bg=TILE, fg=MUTED, font=("Segoe UI", 9), anchor="w", justify="left")
            s.pack(fill="x")
            self.wrap_to(f, s, 120, 20)
            self.tiles[key] = (v, s)
        # wave alert
        al = tk.Frame(live, bg=CARD)
        al.pack(fill="x", pady=(4, 0))
        tk.Label(al, text="🔔 Alert me when a run reaches wave", bg=CARD, fg=FG,
                 font=("Segoe UI", 10)).pack(side="left")
        self.v_alert = tk.StringVar(value=str(self.s.get("alert_wave", 40)))
        ttk.Spinbox(al, from_=2, to=501, width=5, textvariable=self.v_alert,
                    command=self.alert_changed).pack(side="left", padx=6)
        self.alert_btn = ttk.Button(al, text="Set alert", command=self.toggle_alert)
        self.alert_btn.pack(side="left")
        self.v_alert_keep = tk.BooleanVar(value=self.s.get("alert_keep", False))
        ttk.Checkbutton(al, text="Keep it on", variable=self.v_alert_keep,
                        command=self.alert_keep_changed).pack(side="left", padx=(10, 0))
        self.alert_lbl = tk.Label(al, text="", bg=CARD, fg=ACCENT, font=("Segoe UI", 10), anchor="w")
        self.alert_lbl.pack(side="left", padx=10, fill="x", expand=True)
        self.alert_wave = None                 # armed alert's wave
        self.alert_below = False               # a run has been below that wave since it was armed
        self.alert_hits = []                   # times a kept alert went off (since it was set)
        if self.s.get("alert_keep", False) and self.s.get("alert_armed", False):
            self.root.after(500, self.toggle_alert)  # a kept alert survives a restart of the helper
        self.rt, self._rt_key = runtime.Totals([], []), "none"
        self._live_wave, self._wave_began = None, None
        flt = ttk.Frame(tab)
        flt.pack(fill="x", pady=(10, 0))
        ttk.Label(flt, text="Show runs:", background=BG).pack(side="left")
        self.v_hpf = tk.StringVar(value="All runs")
        self.hp_cb = ttk.Combobox(flt, textvariable=self.v_hpf, values=["All runs"], state="readonly", width=62)
        self.hp_cb.pack(side="left", padx=6)
        self.hp_cb.bind("<<ComboboxSelected>>", lambda e: self.redraw_runs())
        self.hp_tint = []                    # per dropdown row: True = a build with more than 10 runs
        self.hp_cb.configure(postcommand=lambda: self.hp_cb.after_idle(self.tint_run_list))
        # hide the early waves on the charts (they stop being interesting as builds get stronger)
        ttk.Label(flt, text="Hide waves below", background=BG).pack(side="left", padx=(14, 0))
        self.v_wave_from = tk.StringVar(value=str(self.s.get("runs_from_wave", 1)))
        sp = ttk.Spinbox(flt, from_=1, to=501, increment=5, width=5, textvariable=self.v_wave_from,
                         command=self.wave_from_changed)
        sp.pack(side="left", padx=6)
        sp.bind("<Return>", lambda e: self.wave_from_changed())
        sp.bind("<FocusOut>", lambda e: self.wave_from_changed())
        self.run_sum = ttk.Label(tab, text="", foreground=MUTED, background=BG)
        self.run_sum.pack(anchor="w", pady=(6, 0))
        # hovering a chart shows that wave's details here (above the charts, so it's never cut off)
        self.hover_lbl = tk.Label(tab, text="Point at a wave on a chart for its timing · click it to set the alert",
                                  fg=MUTED, bg=BG, font=("Segoe UI", 11), anchor="nw", justify="left", height=3)
        self.hover_lbl.pack(fill="x", pady=(4, 0))
        self.wrap_to(tab, self.hover_lbl, 300, 10)

        self.charts = {}
        for key, title in [("ends", "Where runs end  (% of runs that died on each wave)"),
                           ("health", "Health left when each wave ends  (average % of max health)")]:
            if key == "health":
                title += "  ·  white dots = this run"
            ttk.Label(tab, text=title, style="Head.TLabel").pack(anchor="w", pady=(6, 4))
            c = tk.Canvas(tab, height=180, bg=CARD, highlightthickness=0)
            c.pack(fill="x")
            c.bind("<Configure>", lambda e: self.chart_resized(e))
            c.bind("<Motion>", lambda e, k=key: self.chart_hover(k, e.x))
            c.bind("<Leave>", lambda e: self.hover_lbl.configure(
                text="Point at a wave on a chart for its timing · click it to set the alert", fg=MUTED))
            c.bind("<Button-1>", lambda e, k=key: self.chart_click(k, e.x))
            self.charts[key] = c

    def totals(self):
        """Running totals (runtime.Totals) over the runs picked in "Show runs". Built once per
        selection (~0.15 s); after that each finished run is added as it ends (totals_add_run)."""
        f = self.v_hpf.get() if hasattr(self, "v_hpf") else "All runs"
        key = int(f.split()[1]) if f.startswith("Build ") else None
        if self._rt_key != key:
            self.rt = runtime.Totals(self.runs_rows, self.wave_rows, key)
            self._rt_key = key
        return self.rt

    def totals_add_run(self, row):
        """A run just ended: add it (and its waves, the newest rows) to the totals."""
        if self._rt_key == "none":
            return                                   # not built yet: it'll include this run
        rid, waves = str(row.get("run_id")), []
        for w in reversed(self.wave_rows):
            if str(w.get("run_id")) != rid:
                break
            waves.append(w)
        self.totals().add_run(row, waves[::-1])

    def build_label(self, b):
        """e.g. 'Build 26 onward · 12-02 16:13 · Armor 14 -> 19, Spawn Time 7.6s -> 7.2s'"""
        i = next((j for j, x in enumerate(self.builds) if x is b), None)
        ch = self.build_diff(self.builds[i - 1], b) if i else []
        if self.mark_of(b):
            ch = [f"✎ {self.mark_of(b)}"] + ch
        txt = f"Build {b['build_id']} onward · {b['time'][5:16]}"
        if ch:
            more = f" (+{len(ch) - 2} more)" if len(ch) > 2 else ""
            txt += " · " + ", ".join(ch[:2]) + more
        return txt

    RUN_TINT = "#2b3d5c"                     # builds with more than 10 runs recorded: slightly blue

    def tint_run_list(self):
        """Colour the "Show runs" dropdown rows of builds that have more than 10 runs of their own
        (the combobox refills its list each time it opens, so this runs after every opening)."""
        try:
            lb = self.hp_cb.tk.eval(f"ttk::combobox::PopdownWindow {self.hp_cb}") + ".f.l"
            for i, blue in enumerate(self.hp_tint):
                self.hp_cb.tk.call(lb, "itemconfigure", i, "-background", self.RUN_TINT if blue else CARD)
        except tk.TclError:
            pass

    def wave_from_changed(self):
        """'Hide waves below': saved, so it survives a restart."""
        try:
            w = max(1, int(self.v_wave_from.get()))
        except ValueError:
            return
        if w != self.s.get("runs_from_wave", 1):
            self.s["runs_from_wave"] = w
            save_settings(self.s)
        self.redraw_runs()

    def chart_from(self, N):
        """First wave drawn on the charts: the 'Hide waves below' setting, but always leaving
        at least 10 waves on show."""
        return max(1, min(int(self.s.get("runs_from_wave", 1)), N - 9))

    def chart_span(self):
        top = max([int(r["end_wave"]) for r in self.runs_rows]
                  + [self.tracker.wave or 0, self.tracker.best or 0, 20])
        return min(501, top + 1)          # was capped at 100, then 400: runs now go past it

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

    def _cfg(self, w, **kw):
        """w.configure(**kw), skipped when nothing would change: setting a label to the text it
        already shows still makes Tk lay the window out again (several times a second, that adds up)."""
        kw = {k: v for k, v in kw.items() if str(w.cget(k)) != str(v)}   # (reading a value is cheap)
        if kw:
            w.configure(**kw)

    def runs_visible(self):
        try:
            return self.nb.select() == str(self.runs_tab)
        except (AttributeError, tk.TclError):
            return True

    def runs_shown(self):
        if getattr(self, "_runs_dirty", False) and self.runs_visible():
            self.redraw_runs()

    def chart_resized(self, e):
        """A chart changed size: redraw once it has settled (a drag-resize sends dozens of these),
        and only if its width really changed."""
        if getattr(e.widget, "_drawn_w", None) == e.width:
            return
        e.widget._drawn_w = e.width
        if getattr(self, "_resize_job", None):
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after(120, self.redraw_runs)

    RUNS_REDRAW_GAP = 10.0     # s: a full Runs-page redraw costs ~1 s; mid-run waves needn't each get one

    def redraw_runs_soon(self, now=False):
        """Redraw the Runs page now (a run ended), or for a finished wave at most every RUNS_REDRAW_GAP s:
        with the Runs tab open, a redraw per wave kept the window busy for most of a long run (and,
        sharing Python's lock, slowed the worker too)."""
        if now:
            self.redraw_runs()
            return
        if getattr(self, "_runs_soon_job", None):
            return                                       # one already scheduled: it'll include this wave
        wait = self.RUNS_REDRAW_GAP - (time.time() - getattr(self, "_runs_drawn_t", 0))
        if wait <= 0:
            self.redraw_runs()
            return

        def go():
            self._runs_soon_job = None
            self.redraw_runs()
        self._runs_soon_job = self.root.after(int(wait * 1000), go)

    def redraw_runs(self):
        if not hasattr(self, "charts"):
            return
        self._runs_drawn_t = time.time()
        self._resize_job = None
        if not self.runs_visible():           # drawn when the tab is next shown
            self._runs_dirty = True
            return
        self._runs_dirty = False
        self.hp_cb.configure(values=["All runs"] + [self.build_label(b) for b in reversed(self.builds)])
        per = collections.Counter(str(r.get("build_id", "")) for r in self.runs_rows)
        self.hp_tint = [False] + [per[str(b["build_id"])] > 10 for b in reversed(self.builds)]
        rt = self.totals()
        if rt.runs:
            ws = sorted(e for e, _, _ in rt.runs)
            self.run_sum.configure(text=f"{len(ws)} runs · average end wave {sum(ws) / len(ws):.1f} · "
                                        f"median {ws[len(ws) // 2]} · best {ws[-1]}")
        else:
            self.run_sum.configure(text="No finished runs recorded yet")
        N = self.chart_span()
        self._bars(self.charts["ends"], rt.ends_pct(), N, "#7cc4ff", lambda v: f"{v:.0f}%")
        self._bars(self.charts["health"], rt.health_avg(), N, GOOD, lambda v: f"{v:.0f}%", ymax=100)
        self.draw_live_run(N)

    def live_waves(self):
        """{wave: health %} for the waves this run has finished so far."""
        rid, out = str(self.tracker.run_id), {}
        for w in reversed(self.wave_rows):           # this run's rows are the newest ones
            if str(w.get("run_id")) != rid:
                break
            if str(w.get("health_pct", "")) not in ("", "None"):
                out[int(w["wave"])] = float(w["health_pct"])
        return out

    def draw_live_run(self, N):
        """Overlay this run on the charts and compare it with the runs picked in "Show runs"."""
        mine = self.live_waves()
        c = self.charts["health"]
        if hasattr(c, "_geom"):
            L, pw, _, lo = c._geom
            H, T, B = int(c["height"]), 10, 20
            for wv, pct in mine.items():
                if lo <= wv <= N:
                    x, y = L + (wv - lo + 0.5) * pw, T + (H - T - B) * (1 - min(pct, 100) / 100)
                    c.create_oval(x - 3, y - 3, x + 3, y + 3, fill="white", outline=CARD)
        cur = self.tracker.wave
        for ce in (self.charts["ends"], self.charts["health"]):
            if cur and hasattr(ce, "_geom") and ce._geom[3] <= cur <= N:    # where this run is now
                L, pw, _, lo = ce._geom
                x = L + (cur - lo + 0.5) * pw
                ce.create_line(x, 6, x, int(ce["height"]) - 20, fill="white", dash=(3, 2))
                ce.create_text(x + 4, 8, text="now", anchor="w", fill="white", font=("Segoe UI", 8))

        rt = self.totals()                           # finished runs only: never this one
        others = rt.runs
        T = self.tiles
        for key in ("last", "vs", "past", "alike"):
            T[key][0].configure(text="–", fg=FG); T[key][1].configure(text="")
        if not mine:
            T["last"][1].configure(text="No waves finished yet this run." if cur else "")
            return
        w = max(mine)
        pct = mine[w]
        # the same wave in the selected runs (this run left out)
        theirs = [p for p, _ in rt.health.get(w, ())]
        avg = sum(theirs) / len(theirs) if theirs else None
        col = FG if avg is None else GOOD if pct >= avg + 3 else WARN if pct <= avg - 3 else FG
        T["last"][0].configure(text=f"Wave {w} · {pct:.0f}%", fg=col)
        T["last"][1].configure(text=f"health left when wave {w} ended")
        if not theirs:
            T["vs"][0].configure(text="New ground!", fg=GOOD)
            T["vs"][1].configure(text=f"none of the selected runs got past wave {w - 1}")
            return
        better = 100 * sum(1 for x in theirs if x < pct) / len(theirs)
        T["vs"][0].configure(text=f"{better:.0f}%", fg=col)
        T["vs"][1].configure(text=f"of {len(theirs)} runs had less health at wave {w} · their average {avg:.0f}%")
        if others:
            reached = 100 * sum(1 for e, _, _ in others if e > w) / len(others)
            T["past"][0].configure(text=f"{reached:.0f}%")
            T["past"][1].configure(text=f"of {len(others)} selected runs finished wave {w}")
        # how far did runs that were about this healthy at this wave go?
        alike = [e for p, e in rt.health.get(w, ()) if abs(p - pct) <= 10]
        if len(alike) >= 3:
            T["alike"][0].configure(text=f"Wave {sum(alike) / len(alike):.1f}")
            T["alike"][1].configure(text=f"on average · best {max(alike)} · {len(alike)} runs within 10% "
                                         f"of this health at wave {w}")
        else:
            T["alike"][1].configure(text=f"too few runs within 10% of this health at wave {w}")

    def _bars(self, c, vals, N, color, fmt, ymax=None):
        c.delete("all")
        W, H = max(c.winfo_width(), 300), int(c["height"])
        L, R, T, B = 34, 8, 10, 20
        lo = self.chart_from(N)
        vals = {w: v for w, v in vals.items() if w >= lo}     # hidden early waves don't set the scale
        pw = (W - L - R) / (N - lo + 1)
        top = ymax or max([10.0] + [v * 1.15 for v in vals.values()])
        for frac in (0, 0.5, 1):
            y = T + (H - T - B) * (1 - frac)
            c.create_line(L, y, W - R, y, fill="#3a3d47")
            c.create_text(L - 4, y, text=fmt(top * frac), anchor="e", fill=MUTED, font=("Segoe UI", 8))
        step = next(k for k in (5, 10, 20, 50, 100) if k * pw >= 24)    # wave labels mustn't overlap
        for w in range(lo, N + 1):
            x0 = L + (w - lo) * pw
            if w == lo or w % step == 0:
                c.create_text(x0 + pw / 2, H - B + 10, text=str(w), fill=MUTED, font=("Segoe UI", 8))
            v = vals.get(w)
            if v:
                y = T + (H - T - B) * (1 - min(v, top) / top)
                c.create_rectangle(x0 + max(1, pw * 0.15), y, x0 + pw - max(1, pw * 0.15), H - B, fill=color, width=0)
        if not vals:
            c.create_text(W / 2, H / 2 - 5, text="No data yet", fill=MUTED, font=("Segoe UI", 10))
        c._geom = (L, pw, N, lo)

    def chart_hover(self, key, x):
        c = self.charts[key]
        if not hasattr(c, "_geom"):
            return
        L, pw, N, lo = c._geom
        w = int((x - L) // pw) + lo
        if not lo <= w <= N:
            self.hover_lbl.configure(text=""); return
        rt = self.totals()
        ends, ends_pct = rt.ends, rt.ends_pct()
        if key == "ends":
            reached = sum(c2 for wv, c2 in ends.items() if wv >= w)
            n = sum(ends.values())
            txt = (f"Wave {w}: {ends.get(w, 0)} of {n} runs ended here ({ends_pct.get(w, 0):.0f}%) · "
                   f"{100 * reached / n:.0f}% of runs reached wave {w}") if n else f"Wave {w}: no runs yet"
        else:
            v = [p for p, _ in rt.health.get(w, ())]
            txt = (f"Wave {w}: average {sum(v) / len(v):.0f}% health left (lowest {min(v):.0f}%, highest {max(v):.0f}%, "
                   f"{len(v)} runs)") if v else f"Wave {w}: no data yet"
        self.hover_lbl.configure(text=txt + "\n" + self.wave_timing(w), fg=ACCENT)

    def chart_click(self, key, x):
        c = self.charts[key]
        if not hasattr(c, "_geom"):
            return
        L, pw, N, lo = c._geom
        w = int((x - L) // pw) + lo
        if 2 <= w <= N:
            self.v_alert.set(str(w))
            self.alert_changed()
            if self.alert_wave is None:
                self.toggle_alert()

    # ---------------------------------------------------------- run timing + wave alert
    def in_wave(self, now=None):
        """Seconds the current run has spent on its current wave (0 if we joined mid-wave)."""
        return max(0.0, (now or time.time()) - self._wave_began) if self._wave_began else 0.0

    def eta_text(self, w, now=None):
        """'in ~0:51 (21:45)' for when a run reaches wave w, or '' if no run is being watched."""
        cur = self.tracker.wave
        if cur is None or self.tracker.dead:
            return "", None
        now = now or time.time()
        secs, this_run = self.totals().eta(w, cur, self.in_wave(now))
        at = datetime.datetime.fromtimestamp(now + secs).strftime("%H:%M")
        return f"in ~{runtime.fmt(secs)} (≈{at})", this_run

    def wave_timing(self, w):
        avg = self.totals().to_reach(w)
        txt = f"⏱ Runs reach wave {w} about {runtime.fmt(avg)} after they start"
        eta, this_run = self.eta_text(w)
        if eta and this_run:
            txt += f" · this run: {eta}"
        elif eta:
            left = self.totals().remaining(self.tracker.wave, self.in_wave())
            txt += (f" · this run is past it, so the next run: {eta}"
                    f" = ~{runtime.fmt(left)} left in this run + {runtime.fmt(avg)}")
        return txt

    def alert_changed(self):
        try:
            w = int(self.v_alert.get())
        except ValueError:
            return
        self.s["alert_wave"] = w
        save_settings(self.s)
        if self.alert_wave is not None:          # re-arm on the new wave
            self.alert_wave = None
            self.toggle_alert()

    def alert_keep_changed(self):
        """Keep it on: the alert stays armed after going off and goes off again for every run that
        reaches the wave. Off: it clears the next time it goes off (as before)."""
        self.s["alert_keep"] = self.v_alert_keep.get()
        self.s["alert_armed"] = self.alert_wave is not None and self.s["alert_keep"]
        save_settings(self.s)
        self.update_live()

    def toggle_alert(self):
        if self.alert_wave is not None:
            self.alert_wave = None
            self.alert_btn.configure(text="Set alert")
            self.s["alert_armed"] = False
            save_settings(self.s)
            self.update_live()
            return
        try:
            w = int(self.v_alert.get())
        except ValueError:
            return
        self.alert_wave = w
        self.alert_hits = []
        cur = self.tracker.wave
        self.alert_below = cur is None or cur < w
        self.alert_btn.configure(text="Cancel alert")
        self.s["alert_armed"] = bool(self.s.get("alert_keep", False))
        save_settings(self.s)
        self.update_live()

    def check_alert(self):
        w, cur = self.alert_wave, self.tracker.wave
        if w is None or cur is None or self.tracker.dead:
            return
        if cur < w:
            self.alert_below = True
        elif self.alert_below:
            if self.v_alert_keep.get():         # kept: wait for the next run to come up from below
                self.alert_below = False
                self.alert_hits.append(time.time())
            else:
                self.alert_wave = None
                self.alert_btn.configure(text="Set alert")
                self.s["alert_armed"] = False
                save_settings(self.s)
            self.chime("wave_alert", f"Run #{self.tracker.run_id} reached wave {cur} (alert for wave {w})")
            self.notify("wave_alert", f"Run reached wave {cur}", f"Run #{self.tracker.run_id} hit your wave {w} alert.")
            self.alert_lbl.configure(text=f"✔ reached wave {w} at {datetime.datetime.now():%H:%M}")

    def check_best(self):
        """New best wave: the game's own "Best Wave" goes up while the current (confirmed) wave is
        that wave. The first reading is just the starting point."""
        tr = self.tracker
        b = tr.best
        if not b or tr.wave is None or tr.dead:
            return
        prev = getattr(self, "_best_seen", None)
        if prev is None or b < prev:
            self._best_seen = max(prev or 0, b) if prev is not None else b
            return
        if b > prev and tr.wave == b:
            self._best_seen = b
            self.chime("best_wave", f"New best wave: {b}! (Run #{tr.run_id})")
            self.notify("best_wave", f"New best wave: {b}!", f"Run #{tr.run_id} is now on wave {b}.")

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

    def draw_hpbar(self):
        c = self.run_hpbar
        W, H = max(c.winfo_width(), 100), int(c["height"])
        hp = self.tracker.health if self.tracker.wave is not None else None
        if getattr(c, "_last", None) == (W, hp):
            return
        c._last = (W, hp)
        c.delete("all")
        if not hp or not hp[1]:
            c.create_text(8, H / 2, text="Health –", anchor="w", fill=MUTED, font=("Segoe UI Semibold", 11))
            return
        f = max(0.0, min(1.0, hp[0] / hp[1]))
        col = GOOD if f > 0.5 else WARN if f > 0.25 else "#ff6b6b"
        c.create_rectangle(0, 0, W * f, H, fill=col, width=0)
        c.create_text(8, H / 2, text=f"Health {hp[0]:,} / {hp[1]:,}  ·  {100 * f:.0f}%", anchor="w",
                      fill="#111" if f > 0.3 else FG, font=("Segoe UI Semibold", 11))

    def update_live(self, now=None):
        """The parts of the live panel that change every second: wave, health, run time, ETAs."""
        if not hasattr(self, "tiles"):
            return
        tr, now = self.tracker, now or time.time()
        if tr.wave != self._live_wave:               # time each wave from when we first see it
            self._wave_began = now if self._live_wave is not None and tr.wave is not None else None
            self._live_wave = tr.wave
        self.draw_hpbar()
        T = self.tiles
        ct = self.ntracker
        if (tr.wave is None or tr.dead) and ct.wave is not None and now - getattr(self, "n_seen", 0) < 10:
            self._cfg(self.run_wave, text=f"Normal-mode wave {ct.wave}", fg=FG)
            self._cfg(self.run_live, text=f"Normal-mode run  ·  best wave {ct.best}  ·  "
                                         "added to the archive, not to your corruption data")
            self._cfg(T["time"][0], text="–"); self._cfg(T["time"][1], text="")
            self._cfg(T["end"][0], text="–"); self._cfg(T["end"][1], text="")
        elif tr.wave is None or tr.dead:
            self._cfg(self.run_wave, text="Wave –")
            self._cfg(self.run_live, text="Run over - waiting for the next one" if tr.dead
                                    else "Waiting for the event playfield…")
            self._cfg(T["time"][0], text="–"); self._cfg(T["time"][1], text="")
            self._cfg(T["end"][0], text="–"); self._cfg(T["end"][1], text="")
        else:
            cur = tr.wave
            self._cfg(self.run_wave, text=f"Wave {cur}", fg=GOOD if tr.best and cur >= tr.best else FG)
            self._cfg(self.run_live, text=f"Run #{tr.run_id}  ·  best wave {tr.best}" +
                                    ("  ·  new best!" if tr.best and cur >= tr.best else ""))
            usual = self.totals().to_reach(cur) + self.in_wave(now)
            if tr.seen_from_start and tr.run_start:
                el = now - tr.run_start
                d = el - usual
                self._cfg(T["time"][0], text=runtime.fmt(el))
                self._cfg(T["time"][1], text=(f"{runtime.fmt(abs(d))} {'slower' if d > 0 else 'faster'} than usual"
                                             if abs(d) >= 5 else "right on the usual pace"))
            else:
                self._cfg(T["time"][0], text=f"~{runtime.fmt(usual)}")
                self._cfg(T["time"][1], text="estimated (joined this run partway)")
            ex = self.totals().expected_end(cur)
            if ex:
                avg_end, best_end, n = ex
                left = self.totals().remaining(cur, self.in_wave(now))
                self._cfg(T["end"][0], text=f"Wave {avg_end:.1f}")
                self._cfg(T["end"][1], text=f"in ~{runtime.fmt(left)} · best {best_end} · from {n} runs that "
                                           f"reached wave {cur}")
            else:
                self._cfg(T["end"][0], text="Uncharted")
                self._cfg(T["end"][1], text=f"no selected run has reached wave {cur} before")
        if self.alert_wave is not None:
            eta, this_run = self.eta_text(self.alert_wave, now)
            who = "this run" if this_run else "next run"
            text = f"{who}: {eta.replace('in ', '')}" if eta else "armed"
            if self.alert_hits:                 # a kept alert that has gone off already
                n = len(self.alert_hits)
                text = (f"✔ {datetime.datetime.fromtimestamp(self.alert_hits[-1]):%H:%M}"
                        + (f" ({n}×)" if n > 1 else "") + " · " + text)
            self._cfg(self.alert_lbl, text=text)
        elif not self.alert_lbl.cget("text").startswith("✔"):
            self._cfg(self.alert_lbl, text="")

    def engine_track(self, mode, tr):
        """Tell the engine which wave the tracker has confirmed and steady (not mid-change, not
        dead), for the enemy stats reader. None while unsure."""
        steady = (tr.wave is not None and not tr.dead and tr.pending in (None, tr.wave) and tr.next_seen == 0)
        bid = self.cur_build.get("build_id", "") if self.cur_build else ""
        tracks = getattr(self.engine, "track", {})
        tracks[mode] = (tr.wave, tr.run_id, bid) if steady else None
        self.engine.track = tracks
        if mode == "corruption" and steady:
            self.auto_replay_check(tr, bid)

    AUTO_REPLAY_FROM = 250      # Snow King waves from here up
    AUTO_REPLAY_MAX = 600       # then stop (each OBS replay is ~9 MB, so ~5.4 GB): delete rows of data/auto_replays.csv for more

    def auto_replay_check(self, tr, bid):
        """Once the wave after a Snow King wave (250 up) is confirmed, ask OBS to save its last 30 s:
        the boss wave and the few before it, for measuring where health goes around boss waves
        (asked for by the planner, Dec 17). Through OBS's WebSocket server - no key presses. Each save
        gets a row in data/auto_replays.csv (time, run, boss wave) to find its video by."""
        w = tr.wave
        if TESTING or not w or w % 5 != 1 or w - 1 < self.AUTO_REPLAY_FROM:
            return
        key = (tr.run_id, w - 1)
        if getattr(self, "auto_replay_last", None) == key:
            return
        self.auto_replay_last = key
        threading.Thread(target=self._auto_replay, args=(key, bid), name="auto-replay", daemon=True).start()

    def _auto_replay(self, key, bid):
        try:
            n = 0
            if os.path.exists(AUTO_REPLAYS_CSV):
                with open(AUTO_REPLAYS_CSV, encoding="utf-8") as f:
                    n = sum(1 for line in f if line.strip()) - 1
            if n >= self.AUTO_REPLAY_MAX:
                if not getattr(self, "auto_replay_full", False):
                    self.auto_replay_full = True
                    self.engine.log(f"Auto replays: {n} saved already - not saving more (the limit is "
                                    f"{self.AUTO_REPLAY_MAX}; see data/auto_replays.csv).")
                return
            time.sleep(1.5)
            why = obsws.save_replay()
            new = not os.path.exists(AUTO_REPLAYS_CSV)
            with open(AUTO_REPLAYS_CSV, "a", encoding="utf-8", newline="") as f:
                if new:
                    f.write("time,run_id,build_id,boss_wave,saved,note\n")
                note = (why or "").replace(",", ";").replace("\n", " ")
                f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S},{key[0]},{bid},{key[1]},{int(why is None)},{note}\n")
            was = getattr(self, "auto_replay_err", None)
            self.auto_replay_err = why
            if why and why != was:
                self.engine.log(f"Auto replay after Snow King wave {key[1]}: couldn't save - {why}.")
            elif not why and (was or not getattr(self, "auto_replay_said", False)):
                self.auto_replay_said = True
                self.engine.log(f"Auto replay: OBS saved the last 30 s after Snow King wave {key[1]} "
                                f"(Videos\\Obelisk replays; listed in data/auto_replays.csv). Every boss wave from "
                                f"{self.AUTO_REPLAY_FROM} up does the same, quietly.")
        except Exception as e:
            self.engine.log(f"Auto replay: {e!r}")

    def on_hud(self, wave, health, t, enemy=None):
        self.ntracker.last_seen = 0.0        # (and the same the other way round)
        for kind, row in self.tracker.observe(wave, health, t, enemy):
            if kind == "wave_done":
                self.wave_rows.append(row)
                self.enemies_refresh()
            else:
                self.runs_rows.append(row)
                self.totals_add_run(row)
                self.log(f"Run ended on wave {row['end_wave']} (max health {row['max_health']}).")
            self.redraw_runs_soon(now=kind != "wave_done")
        tr = self.tracker
        self.engine_track("corruption", tr)
        # Max health must show the same value in 6 readings in a row (~3 s) before we trust it:
        # a single misread (e.g. 318 read as 319) used to start a pointless new build.
        if health is not None:
            cand, n = getattr(self, "_max_cand", (None, 0))
            n = n + 1 if health[1] == cand else 1
            self._max_cand = (health[1], n)
            if n >= 6:
                self.max_confirmed = health[1]
        # (A max health rise used to start a new build. It mostly comes from best-wave milestones,
        # which the planning treats as part of the run, not a new build - and each build cost a
        # 5 s recalculation. Runs still record their max health; builds come from stat reads.)
        self.check_alert()
        self.check_best()
        self.update_live(t)

    def on_hud_n(self, wave, health, t, enemy=None):
        """Normal mode (before corruption): added to data/archive_before_corruption, never mixed into
        corruption's runs, builds, best wave or charts."""
        self.tracker.last_seen = 0.0         # switching modes isn't a death: the corruption run is just left
        steps = self.ntracker.observe(wave, health, t, enemy)
        self.engine_track("normal", self.ntracker)
        for kind, row in steps:
            if kind == "run_end":
                self.log(f"Normal-mode run ended on wave {row['end_wave']} (added to the archive).")
        self.n_seen = t
        self.update_live(t)

    # ---------------------------------------------------------- upgrades tab (snowflake planner)
    def _build_upgrades(self, tab):
        top = ttk.Frame(tab)
        top.pack(fill="x")
        ttk.Label(top, text="Snowflake upgrades", style="Head.TLabel").pack(side="left")
        ttk.Label(top, text="Flakes caught:", background=BG).pack(side="left", padx=(20, 4))
        self.catch_opts = [("Helper collects them (100%)", 1.0), ("Half of them (50%)", 0.5),
                           ("Auto Catch only (0%)", 0.0)]
        cur = self.s.get("snow_catch", 1.0)
        self.v_catch = tk.StringVar(value=next((t for t, v in self.catch_opts if v == cur), self.catch_opts[0][0]))
        cb = ttk.Combobox(top, textvariable=self.v_catch, values=[t for t, _ in self.catch_opts],
                          state="readonly", width=26)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self.levels_changed())

        card = ttk.Frame(tab, style="Card.TFrame", padding=(10, 8))
        card.pack(fill="x", pady=(8, 0))
        self.lv_vars, self.lv_next = [], []
        lv = self.s.get("snow_levels", [0] * 7)
        for i in range(7):
            ttk.Label(card, text=planner.LONG_NAMES[i], style="Card.TLabel", width=38).grid(row=i, column=0, sticky="w")
            ttk.Button(card, text="-", width=2, command=lambda i=i: self.bump_level(i, -1)).grid(row=i, column=1)
            v = tk.StringVar(value=str(lv[i]))
            e = ttk.Entry(card, textvariable=v, width=4, justify="center")
            e.grid(row=i, column=2, padx=2)
            e.bind("<FocusOut>", lambda ev: self.levels_changed())
            e.bind("<Return>", lambda ev: self.levels_changed())
            ttk.Button(card, text="+", width=2, command=lambda i=i: self.bump_level(i, 1)).grid(row=i, column=3)
            ttk.Label(card, text=f"/ {planner.CAPS[i]}", style="Muted.TLabel", width=5).grid(row=i, column=4, sticky="w")
            nx = ttk.Label(card, text="", style="Muted.TLabel", width=20)
            nx.grid(row=i, column=5, sticky="w", padx=(10, 0))
            self.lv_vars.append(v); self.lv_next.append(nx)

        self.rate_lbl = ttk.Label(tab, text="", background=BG, font=("Segoe UI Semibold", 10))
        self.rate_lbl.pack(anchor="w", pady=(10, 0))
        self.next_lbl = tk.Label(tab, text="Calculating…", bg="#70212b", fg=FG, font=("Segoe UI Semibold", 11),
                                 anchor="w", padx=10, pady=6)
        self.next_lbl.pack(fill="x", pady=(6, 0))
        opt = ttk.Frame(tab)
        opt.pack(fill="x", pady=(6, 0))
        self.v_afford = tk.BooleanVar(value=self.s.get("afford_alert", True))
        ttk.Checkbutton(opt, text="Chime when I can afford the next purchase", variable=self.v_afford,
                        command=self.afford_changed, style="Plain.TCheckbutton").pack(side="left")
        ttk.Button(opt, text="Read snowflake upgrades", command=self.read_snow_now).pack(side="right")
        ttk.Label(tab, text="Buying order (fastest way to max every snowflake upgrade)", style="Head.TLabel").pack(
            anchor="w", pady=(10, 4))
        pf = ttk.Frame(tab, style="Card.TFrame")
        pf.pack(fill="both", expand=True)
        self.plan_txt = tk.Text(pf, height=9, bg=CARD, fg=FG, relief="flat", font=("Consolas", 9), wrap="none",
                                state="disabled", padx=8, pady=6)
        self.plan_txt.pack(fill="both", expand=True)
        self.plan_txt.tag_configure("muted", foreground=MUTED)
        self.plan_txt.tag_configure("first", foreground=ACCENT)
        ttk.Label(tab, text=("Planner maths from danik2212's Snowflake Upgrade Planner "
                             "(danik2212.github.io/ObeliskMinerIdleEventOptimizer). Times assume you start from zero "
                             "snowflakes and buy each upgrade as soon as you can afford it. When you spend snowflakes "
                             "the helper works out which upgrade you bought and updates the level for you."),
                  foreground=MUTED, background=BG, font=("Segoe UI", 9), wraplength=700, justify="left").pack(
            anchor="w", pady=(6, 0))
        self.levels_changed(initial=True)

    def on_snowlevels(self, got):
        """Levels read from the Snowflakes tab: {pattern row: level} (row 7 = Bonus Snowfall)."""
        cur = self.get_levels()
        lv = list(cur)
        pend = getattr(self, "_snow_pending", {})
        for row, level in got.items():
            if row not in snowtab.PLANNER_INDEX:
                continue
            t = snowtab.PLANNER_INDEX[row]
            if level < cur[t]:
                continue                             # upgrades are permanent: a lower reading is a misread
            if level - cur[t] > 2:                   # a big jump must be seen in two separate reads
                if pend.get(t) != level:
                    pend[t] = level
                    continue
            pend.pop(t, None)
            lv[t] = level
        self._snow_pending = pend
        if lv == cur:
            if len(got) >= 6 and not getattr(self, "_snow_quiet", False):
                self.log("Snowflake upgrade levels checked - unchanged.")
            self._snow_quiet = True                  # passive reads repeat every 2 s: log once
            return
        self._snow_quiet = False
        changes = [f"{planner.NAMES[i]} {cur[i]} -> {lv[i]}" for i in range(7) if lv[i] != cur[i]]
        for v, x in zip(self.lv_vars, lv):
            v.set(str(x))
        self.log("Snowflake upgrade levels read from the game: " + "; ".join(changes), "good")
        self.levels_changed()

    def on_seasonal(self, values):
        lv = stats.seasonal_levels(values)
        if lv is None:
            self.log("Couldn't work out your snowflake upgrade levels from the Seasonal panel this time.")
            return
        cur = self.get_levels()
        if lv == cur:
            self.log("Snowflake upgrade levels checked - unchanged.")
            return
        changes = [f"{planner.NAMES[i]} {cur[i]} -> {lv[i]}" for i in range(7) if lv[i] != cur[i]]
        for v, x in zip(self.lv_vars, lv):
            v.set(str(x))
        self.log("Snowflake upgrade levels read from the game: " + "; ".join(changes), "good")
        self.levels_changed()

    def get_levels(self):
        out = []
        for i, v in enumerate(self.lv_vars):
            try:
                x = int(v.get())
            except ValueError:
                x = self.s["snow_levels"][i]
            out.append(max(0, min(planner.CAPS[i], x)))
        return out

    def bump_level(self, i, d):
        lv = self.get_levels()
        lv[i] = max(0, min(planner.CAPS[i], lv[i] + d))
        self.lv_vars[i].set(str(lv[i]))
        self.levels_changed()

    def afford_changed(self):
        self.s["afford_alert"] = self.v_afford.get()
        save_settings(self.s)

    def levels_changed(self, initial=False):
        lv = self.get_levels()
        for i, v in enumerate(self.lv_vars):
            v.set(str(lv[i]))
            c = planner.next_cost(lv, i)
            self.lv_next[i].configure(text=f"next: {c:,}" if c else "maxed")
        catch = dict(self.catch_opts).get(self.v_catch.get(), 1.0)
        if not initial and lv == self.s.get("snow_levels") and catch == self.s.get("snow_catch") and self.plan:
            return
        self.s["snow_levels"], self.s["snow_catch"] = lv, catch
        save_settings(self.s)
        self.plan = None                         # don't show the old plan while the new one is computed
        self.plan_gen += 1
        gen = self.plan_gen
        self.next_lbl.configure(text="Calculating the best buying order…")

        def work():
            res = planner.solve(lv, catch)
            self.plan_q.put((gen, lv, res))
        threading.Thread(target=work, daemon=True).start()

    def on_plan(self, gen, lv, res):
        if gen != self.plan_gen:
            return                                   # levels changed again since
        self.plan = res
        self.afford_alerted = None
        self.refresh_plan()

    def refresh_plan(self):
        if not self.plan:
            return
        rate, rows = self.plan
        measured = self.rate("snowflakes")
        have = self.values.get("snowflakes")
        txt = f"Predicted: {rate:,.0f} snowflakes/hour"
        if measured:
            txt += f"   ·   Measured (last 10 min): {measured:,.0f}/hour"
        self.rate_lbl.configure(text=txt)
        if not rows:
            self.next_lbl.configure(text="All snowflake upgrades are maxed!")
        else:
            r = rows[0]
            line = f"Next: {planner.NAMES[r['track']]} {r['level']}/{planner.CAPS[r['track']]} · {r['cost']:,} snowflakes"
            if have is not None:
                if have >= r["cost"]:
                    line += f"  ·  you have {have:,} - affordable now!"
                else:
                    per_h = measured or rate
                    line += f"  ·  you have {have:,}"
                    if per_h:
                        line += f" - about {self.fmt_mins((r['cost'] - have) / per_h * 60)} to go"
            self.next_lbl.configure(text=line)
        self.plan_txt.configure(state="normal")
        self.plan_txt.delete("1.0", "end")
        self.plan_txt.insert("end", f"{'#':>3}  {'Upgrade':<20}{'Level':>7}{'Cost':>10}{'Rate after':>13}{'Done by':>10}\n", "muted")
        for i, r in enumerate(rows[:15], start=1):
            h = r["hours"]
            when = "" if h is None else (f"{h * 60:.0f} min" if h < 1 else f"{int(h)}h {int(h * 60 % 60):02d}m")
            self.plan_txt.insert("end", f"{i:>3}  {planner.NAMES[r['track']]:<20}{str(r['level']) + '/' + str(planner.CAPS[r['track']]):>7}"
                                        f"{r['cost']:>10,}{r['rate']:>11,.0f}/h{when:>10}\n", "first" if i == 1 else ())
        self.plan_txt.configure(state="disabled")

    def snowflakes_update(self, old, new):
        """Called on every accepted resource reading: afford chime + automatic level tracking."""
        if old is not None and new < old:
            self.detect_purchase(old - new)
        if self.plan and self.plan[1] and self.v_afford.get() and new is not None:
            r = self.plan[1][0]
            key = (r["track"], r["level"])
            if new >= r["cost"] and self.afford_alerted != key:
                self.afford_alerted = key
                self.chime("snow_afford", f"You can afford the next snowflake upgrade: {planner.NAMES[r['track']]} "
                                            f"{r['level']}/{planner.CAPS[r['track']]} ({r['cost']:,} snowflakes)")
        self.refresh_plan()

    def detect_purchase(self, spent):
        """Work out which upgrade(s) a snowflake drop paid for (a few flakes may have been
        collected in between, so the drop can be slightly smaller than the cost)."""
        lv = self.get_levels()
        opts = []
        for t in range(7):
            c1 = planner.next_cost(lv, t)
            if c1 is None:
                continue
            opts.append(((t,), c1))
            for u in range(t, 7):                    # two purchases between readings
                lv2 = list(lv); lv2[t] += 1
                c2 = planner.next_cost(lv2, u)
                if c2 is not None:
                    opts.append(((t, u), c1 + c2))
        tol = max(25, 0.15 * spent)            # flakes keep arriving between the two readings
        hits = [o for o in opts if 0 <= o[1] - spent <= tol]
        singles = [h for h in hits if len(h[0]) == 1]
        pick = singles if singles else hits
        if len(pick) == 1:
            self.last_snow_purchase = time.time()
            for t in pick[0][0]:
                lv[t] += 1
                self.lv_vars[t].set(str(lv[t]))
                self.log(f"Looks like you bought {planner.NAMES[t]} {lv[t]}/{planner.CAPS[t]} - level updated "
                         f"(fix it on the Upgrades tab if not).", "good")
            self.levels_changed()
        elif spent >= 10:
            self.save_bar_evidence("snowflakes")
            self.log(f"Snowflakes dropped by {spent:,}. If you bought snowflake upgrades, update the levels "
                     f"on the Upgrades tab.", "warn")

    # ---------------------------------------------------------- stats tab
    def _build_stats(self, tab):
        head = ttk.Frame(tab)
        head.pack(fill="x")
        self.stats_head = ttk.Label(head, text="Stats not read yet", style="Head.TLabel")
        self.stats_head.pack(side="left")
        self.stats_read_btn = ttk.Button(head, text="Read stats now", command=self.read_stats_now)
        self.stats_read_btn.pack(side="right")
        card = ttk.Frame(tab, style="Card.TFrame", padding=(10, 8))
        card.pack(fill="x", pady=(8, 0))
        self.stat_cells = {}
        names = ["Max Health"] + stats.STATS
        half = (len(names) + 1) // 2
        for i, name in enumerate(names):
            col, row = (0, i) if i < half else (3, i - half)
            ttk.Label(card, text=name, style="Muted.TLabel", width=15).grid(row=row, column=col, sticky="w", padx=(0, 4))
            v = ttk.Label(card, text="-", style="Card.TLabel", width=8, font=("Consolas", 10, "bold"))
            v.grid(row=row, column=col + 1, sticky="w")
            d = ttk.Label(card, text="", style="Muted.TLabel", width=12)
            d.grid(row=row, column=col + 2, sticky="w", padx=(0, 18))
            self.stat_cells[name] = (v, d)
        ttk.Label(tab, text="Event pets", style="Head.TLabel").pack(anchor="w", pady=(14, 4))
        pc = ttk.Frame(tab, style="Card.TFrame", padding=(10, 8))
        pc.pack(fill="x")
        self.pet_cells = []
        for i, p in enumerate(pets.PETS):
            ttk.Label(pc, text=p["name"], style="Card.TLabel", width=14).grid(row=i, column=0, sticky="w")
            a = ttk.Label(pc, text="-", style="Card.TLabel", width=9, font=("Consolas", 10, "bold"))
            a.grid(row=i, column=1, sticky="w")
            b = ttk.Label(pc, text="", style="Muted.TLabel")
            b.grid(row=i, column=2, sticky="w", padx=(8, 0))
            self.pet_cells.append((a, b))
        self.refresh_pets()
        ttk.Label(tab, text="Your enemy debuffs (totals, for the enemy stats recorder)", style="Head.TLabel").pack(
            anchor="w", pady=(14, 4))
        dc = ttk.Frame(tab, style="Card.TFrame", padding=(10, 8))
        dc.pack(fill="x")
        cur = self.s.get("enemy_debuffs") or {}
        self.v_deb = {}
        for i, (d, unit) in enumerate(zip(enemy_stats.DEBUFFS, ["", "", "%", "x"])):
            ttk.Label(dc, text=f"-Enemy {d}{' (' + unit + ')' if unit else ''}", style="Card.TLabel").grid(
                row=0, column=2 * i, sticky="w", padx=(0, 4))
            v = tk.StringVar(value=str(cur.get(d, "")))
            ttk.Entry(dc, textvariable=v, width=6).grid(row=0, column=2 * i + 1, sticky="w", padx=(0, 14))
            self.v_deb[d] = v
        ttk.Button(dc, text="Save", command=self.debuffs_saved).grid(row=0, column=8, sticky="e")
        self.deb_lbl = tk.Label(dc, text="", bg=CARD, fg=MUTED, font=("Segoe UI", 9), anchor="w", justify="left")
        self.deb_lbl.grid(row=1, column=0, columnspan=9, sticky="w", pady=(6, 0))
        self.debuff_info()
        ttk.Label(tab, text="Build history", style="Head.TLabel").pack(anchor="w", pady=(14, 4))
        hf = ttk.Frame(tab, style="Card.TFrame")
        hf.pack(fill="both", expand=True)
        self.hist = tk.Text(hf, height=7, bg=CARD, fg=FG, relief="flat", font=("Consolas", 9), wrap="word",
                            state="disabled", padx=8, pady=6)
        self.hist.pack(fill="both", expand=True)
        self.hist.tag_configure("muted", foreground=MUTED)
        ttk.Label(tab, text=("Stats are read when the app starts and when you press Read stats now (the button "
                             "turns red when your resources went down, so you've probably bought something). "
                             "Snowflake upgrade levels have their own button, Read snowflake upgrades. "
                             "Each new set of stats is a new build; pick a build on the Runs tab to see runs "
                             "from that build onward."), foreground=MUTED, background=BG, font=("Segoe UI", 9),
                  wraplength=700, justify="left").pack(anchor="w", pady=(6, 0))
        self.refresh_stats()

    def debuffs_saved(self):
        vals = {}
        for d, v in self.v_deb.items():
            try:
                vals[d] = float(v.get().strip() or 0)
            except ValueError:
                self.log(f"'{v.get()}' isn't a number (-Enemy {d}).", "warn")
                return
        self.s["enemy_debuffs"] = vals
        self.s["enemy_paused"] = False
        self.engine.said_no_debuffs = False
        self.engine.debuff_checked_run = None
        save_settings(self.s)
        self.clear_warning("enemy_debuffs")
        self.log("Enemy debuff totals saved: " + ", ".join(f"-{v:g} {d}" for d, v in vals.items())
                 + ". Enemy stats recording is on.")
        self.debuff_info()

    def debuff_info(self):
        if not hasattr(self, "deb_lbl"):
            return
        if self.s.get("enemy_debuffs") is None:
            t = "Not entered yet - enemy stats aren't recorded until you do (enter 0 for none)."
        elif self.s.get("enemy_paused"):
            t = "Paused: a recorded Snow King's stats changed. Update these totals and press Save."
        else:
            t = ("The enemy panel shows stats after these debuffs; each recorded row keeps them and the base "
                 "values (shown + debuff). Update them whenever you buy Weary Enemies, Armor Shred and the like.")
        self.deb_lbl.configure(text=t)

    def mark_change(self):
        """Start a new build by hand for a change the stats panel doesn't show (a boon like
        "-2 Enemy Armor, -1 Enemy Attack Damage"), so the Value tab compares before and after it."""
        from tkinter import simpledialog
        if not self.cur_build:
            self.log("Read your stats once first, then mark changes.", "warn")
            return
        note = simpledialog.askstring(
            "Mark a change", "What changed that the stats panel doesn't show?\n"
            "(e.g. \"Frostbite Rune: -2 Enemy Armor, -1 Enemy Attack Damage\")", parent=self.root)
        note = (note or "").strip().replace("\n", " ")
        if not note:
            return
        vals = {k: self.cur_build.get(k, "") for k in BUILD_KEYS}
        self.pending_mark = note                 # new_build picks it up for its log line
        self.new_build(vals, self.cur_build.get("max_health", ""), "marked by hand")
        bid = str(self.cur_build["build_id"])
        self.marks[bid] = note
        tracker._append(MARKS_CSV, ["build_id", "time", "note"],
                        {"build_id": bid, "time": self.cur_build.get("time", ""), "note": note})

    def mark_of(self, b):
        return self.marks.get(str(b.get("build_id"))) if b else None

    def read_stats_now(self):
        """Only the stats panel (tap the health bar, read, close it). Snowflake upgrades have their own button."""
        self.engine.stats_due = True
        self.engine.stats_next_try = 0
        self.log("Will read your stats in a moment.")

    def read_snow_now(self):
        """Only the Snowflakes tab's upgrade levels (switches to that tab, reads, switches back to Fight)."""
        self.engine.snow_due = True
        self.engine.snow_tries = 0
        self.engine.snow_next_try = 0
        self.log("Will read your snowflake upgrades in a moment.")

    def read_refinery_now(self):
        """Only the Refinery tab's upgrades (switches to that tab, reads, switches back to Fight)."""
        self.engine.refinery_due = True
        self.engine.refinery_tries = 0
        self.engine.refinery_next_try = 0
        self.log("Will read your refinery upgrades in a moment.")

    REFINERY_CSV = os.path.join(tracker.DATA, "refinery.csv")
    REFINERY_FIELDS = ["time", "run_id", "section", "upgrade", "level", "max_level", "effect", "build_id"]

    def on_refinery(self, rows):
        """A record only: written to data/refinery.csv and logged. Nothing else uses these levels."""
        old = tracker.load(self.REFINERY_CSV) if os.path.exists(self.REFINERY_CSV) else []
        last_t = old[-1]["time"] if old else None
        before = {(r["section"], r["upgrade"]): r for r in old if r["time"] == last_t}
        now = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}"
        rid = str(self.tracker.run_id or "")
        bid = str(self.cur_build["build_id"]) if self.cur_build else ""
        changes = []
        for r in rows:
            k = (r["section"], r["name"])
            o = before.get(k)
            short = r["section"].replace(" Bar Upgrades", "").replace(" Upgrades", "")
            if o is None:
                if before:
                    changes.append(f"new: {r['name']} ({short}) {r['level']}/{r['max']}")
            elif str(o["level"]) != str(r["level"]) or str(o["max_level"]) != str(r["max"]):
                changes.append(f"{r['name']} ({short}) {o['level']}/{o['max_level']} -> {r['level']}/{r['max']}")
        for r in rows:
            tracker._append(self.REFINERY_CSV, self.REFINERY_FIELDS,
                            {"time": now, "run_id": rid, "section": r["section"], "upgrade": r["name"],
                             "level": r["level"], "max_level": r["max"], "effect": r["effect"], "build_id": bid})
        mult, deb = refinery.totals(rows)
        tot = f"Max Health x{mult:.2f} ({(mult - 1) * 100:+.0f}%)"
        if deb:
            tot += "; enemy " + ", ".join(f"{k} {v:+g}" for k, v in deb.items())
        if not before:
            self.log(f"Refinery upgrades recorded ({len(rows)} rows) - first read. Totals from it: {tot}.")
        elif not changes:
            self.log(f"Refinery upgrades checked - unchanged. Totals: {tot}.")
        else:
            self.log("Refinery upgrades changed: " + "; ".join(changes) + f". Totals: {tot}.")

    @staticmethod
    def build_diff(old, new):
        if not old:
            return []
        out = []
        for k in ["max_health"] + BUILD_KEYS:
            a, b = str(old.get(k, "")), str(new.get(k, ""))
            if a and b and a != b:
                out.append(f"{'Max Health' if k == 'max_health' else k} {a} -> {b}")
        return out

    def refresh_stats(self):
        b = self.cur_build
        prev = self.builds[-2] if len(self.builds) >= 2 else None
        if b:
            when = f" - read {self.stats_read_at:%H:%M}" if self.stats_read_at else f" - since {b['time'][5:16]}"
            self.stats_head.configure(text=f"Current build: #{b['build_id']}{when}")
        for name, (v, d) in self.stat_cells.items():
            key = "max_health" if name == "Max Health" else name
            val = b.get(key, "") if b else ""
            v.configure(text=val or "-")
            old = prev.get(key, "") if prev else ""
            if val and old and val != old:
                up = (stats.number(val) or 0) > (stats.number(old) or 0)
                better = (not up) if key in stats.LOWER_IS_BETTER else up   # e.g. a shorter Spawn Time is better
                d.configure(text=f"{'▲' if better else '▼'} was {old}", foreground=GOOD if better else WARN)
            else:
                d.configure(text="")
        # The build history goes in with ONE insert call: hundreds of separate Tk calls each hand
        # Python's lock to the worker and wait for it back, which took ~2.8 s and starved the
        # worker (stars went untapped) every time a new build came in.
        by_build = collections.defaultdict(list)
        for r in self.runs_rows:
            by_build[str(r.get("build_id", ""))].append(r)
        parts = []
        for i, bb in enumerate(reversed(self.builds)):
            idx = len(self.builds) - 1 - i
            ch = self.build_diff(self.builds[idx - 1] if idx > 0 else None, bb)
            if self.mark_of(bb):
                ch = [f"✎ {self.mark_of(bb)}"] + ch
            runs = by_build.get(str(bb["build_id"]), [])
            avg = f"{sum(int(r['end_wave']) for r in runs) / len(runs):.1f}" if runs else "-"
            if ch:
                line = "    " + "; ".join(ch)
            elif idx == 0:
                line = "    first build recorded"
            else:
                line = "    (no stat changes)"
            parts += [f"#{bb['build_id']}  {bb['time'][5:16]}  ", (),
                      f"{len(runs)} runs, avg end wave {avg}\n", ("muted",), line + "\n", ()]
        self.hist.configure(state="normal")
        self.hist.delete("1.0", "end")
        if parts:
            self.hist.insert("end", *parts)
        self.hist.configure(state="disabled")

    def new_build(self, values, max_hp, reason):
        if self.pet_levels:
            values = dict(values)
            values.update({k: lv for k, lv in zip(PET_KEYS, self.pet_levels)})
        row = tracker.add_build(values, max_hp, BUILD_KEYS)
        prev = self.cur_build
        self.builds.append(row)
        self.cur_build = row
        self.tracker.build_id = row["build_id"]
        ch = self.build_diff(prev, row)
        note = getattr(self, "pending_mark", None)
        self.pending_mark = None
        if note:
            self.marks[str(row["build_id"])] = note
            ch = [f"✎ {note}"] + ch
        self.log(f"New build #{row['build_id']} ({reason})" + (": " + "; ".join(ch) if ch else "."), "good")
        self.redraw_runs()
        self.refresh_stats()

    def on_pets_panel(self, levels):
        """Pet levels from the Event Buddies panels (two matching reads): trusted as they are, so a
        level that was misread before (e.g. from the old on-field labels) is corrected, even downward."""
        cur = self.pet_levels
        if cur is not None and list(levels) == list(cur):
            return
        if cur is None or any(new < old for new, old in zip(levels, cur)):
            if cur is not None:
                self.log("Pet levels corrected from the Event Buddies panels: " + ", ".join(
                    f"{p['name']} Lv {old} -> {new}" for p, old, new in zip(pets.PETS, cur, levels) if new != old), "warn")
            self.pet_pending = (levels, 99)
            self.pet_levels = None                   # take the "first reading" path: no level-up chime
            self.on_pets(levels)
            return
        self.pet_pending = (levels, 99)              # genuine level ups: the usual chime, warning and new build
        self.on_pets(levels)

    def on_pets(self, levels):
        reading, n = self.pet_pending
        n = n + 1 if reading == levels else 1
        self.pet_pending = (levels, n)
        cur = self.pet_levels
        if cur is None:
            if n >= 3:
                self.pet_levels = levels
                self.s["pet_levels"] = levels; save_settings(self.s)
                self.log("Pets: " + ", ".join(f"{p['name']} Lv {lv} ({pets.bonus_text(p, lv)})"
                                              for p, lv in zip(pets.PETS, levels)))
                self.refresh_pets()
                # builds made before pets were tracked don't know their levels: stamp them on now
                if self.cur_build and [str(self.cur_build.get(k, "")) for k in PET_KEYS] != [str(x) for x in levels]:
                    vals = {k: self.cur_build.get(k, "") for k in stats.STATS}
                    self.new_build(vals, self.cur_build.get("max_health", ""), "pet levels recorded")
            return
        if levels == cur:
            return
        if any(new < old for new, old in zip(levels, cur)):
            return                                   # pets don't lose levels: a misread
        jump = max(new - old for new, old in zip(levels, cur))
        if n < (3 if jump == 1 else 6):              # bigger jumps (app was closed) need more proof
            return
        self.pet_levels = levels
        self.s["pet_levels"] = levels; save_settings(self.s)
        ups = [f"{p['name']} levelled up to Lv {new} ({p['bonus']} "
               f"{pets.bonus_text(p, old).split()[0]} -> {pets.bonus_text(p, new).split()[0]})"
               for p, old, new in zip(pets.PETS, cur, levels) if new > old]
        self.chime("pet", "; ".join(ups))
        if any(p["name"] == "Jingle Bug" and new > old for p, old, new in zip(pets.PETS, cur, levels)):
            self.warn("pet", "A pet levelled up, so your Coin Bonus has probably changed - consider refreshing your stats.")
        self.refresh_pets()
        if self.cur_build:
            vals = {k: self.cur_build.get(k, "") for k in stats.STATS}
            self.new_build(vals, self.cur_build.get("max_health", ""), "pet level up")

    def refresh_pets(self):
        if not hasattr(self, "pet_cells"):
            return
        for i, p in enumerate(pets.PETS):
            lv_lbl, bonus_lbl = self.pet_cells[i]
            if self.pet_levels:
                lv = self.pet_levels[i]
                lv_lbl.configure(text=f"Lv {lv}/{p['max']}")
                bonus_lbl.configure(text=f"{pets.bonus_text(p, lv)}   (next level: +{p['per_level']:g}%)")
            else:
                lv_lbl.configure(text="-"); bonus_lbl.configure(text="not read yet")

    def on_stats(self, values, nreads, t, missing=None):
        self.stats_read_at = datetime.datetime.fromtimestamp(t)
        self.clear_warning("stats", "max_health", "pet", "stats_failed")
        cur = self.cur_build or {}
        merged = {k: cur.get(k, "") for k in stats.STATS if cur.get(k)}
        # Upgrades are permanent, so a stat can only move in its "better" direction.
        # A reading that moved the other way must be a misread: keep the last good value.
        for k, v in values.items():
            old, new = stats.number(cur.get(k)), stats.number(v)
            if old is not None and new is not None and new != old:
                worse = new > old if k in stats.LOWER_IS_BETTER else new < old
                if worse:
                    self.log(f"Ignored a {k} reading of {v} (was {cur.get(k)}; upgrades can't lower it).", "warn")
                    continue
            merged[k] = v                        # rows hidden this time keep their last known value
        max_hp = getattr(self, "max_confirmed", None) or cur.get("max_health", "")
        if max_hp and str(cur.get("max_health", "")).isdigit() and int(max_hp) < int(cur["max_health"]):
            max_hp = cur["max_health"]           # max health never goes down
        changed = (not self.cur_build
                   or any(str(merged.get(k, "")) != str(cur.get(k, "")) for k in stats.STATS)
                   or str(max_hp) != str(cur.get("max_health", "")))
        if changed:
            self.new_build(merged, max_hp, f"read {len(values)} of {len(stats.STATS)} stats")
        else:
            self.log(f"Stats checked ({len(values)} of {len(stats.STATS)} read) - no changes.")
            self.refresh_stats()
        if missing:                              # which rows weren't read, and why (they keep their last value)
            self.log("Not read this time (kept the last value): " +
                     "; ".join(f"{k} - {why}" for k, why in missing.items()), "warn")

    # ---------------------------------------------------------- resource rows
    def name_of(self, key):
        return self.s["names"].get(key) or DEFAULT_NAMES.get(key, key)

    def icon_of(self, key):
        if key not in self.icons and key in self.engine.T.icons:
            bgr = rb.icon_image(key, self.engine.T)
            im = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)).resize((20, 20), Image.NEAREST)
            self.icons[key] = ImageTk.PhotoImage(im)
        return self.icons.get(key)

    def ensure_rows(self, keys):
        if keys == self.order:
            return
        self.order = list(keys)
        self.res_hint.grid_forget()
        for w in self.rows.values():
            for x in w.values():
                if isinstance(x, tk.Widget):
                    x.destroy()
        self.rows = {}
        for i, key in enumerate(self.order, start=1):
            w = {}
            z = i % 2                                  # alternate the row fill
            last = i == len(self.order)
            gap = (0, 0) if last else (0, 1)           # the 1 px gap is the row line
            w["bg"] = ttk.Frame(self.res, style=f"Row{z}.TFrame")
            w["bg"].grid(row=i, column=0, columnspan=7, sticky="nsew", pady=gap)
            w["icon"] = ttk.Label(self.res, image=self.icon_of(key), style=f"Row{z}.TLabel")
            w["name"] = ttk.Label(self.res, text=self.name_of(key), style=f"Row{z}.TLabel", width=14)
            w["name"].bind("<Button-3>", lambda e, k=key: self.rename(k))
            w["count"] = ttk.Label(self.res, text="–", style=f"Row{z}.TLabel", width=9, font=("Consolas", 10, "bold"))
            w["gain"] = ttk.Label(self.res, text="", style=f"Row{z}.TLabel", width=11, font=("Consolas", 10))
            w["rate"] = ttk.Label(self.res, text="", style=f"Row{z}.TLabel", width=9, font=("Consolas", 10))
            var = tk.StringVar(value=str(self.s["milestones"].get(key, "")))
            ent = ttk.Entry(self.res, textvariable=var, width=10)
            ent.bind("<FocusOut>", lambda e, k=key, v=var: self.set_milestone(k, v))
            ent.bind("<Return>", lambda e, k=key, v=var: self.set_milestone(k, v))
            w["ms"], w["var"] = ent, var
            w["eta"] = ttk.Label(self.res, text="", style=f"Row{z}m.TLabel", width=18)
            for c, n in enumerate(["icon", "name", "count", "gain", "rate", "ms", "eta"]):
                w[n].grid(row=i, column=c, sticky="w", padx=4, pady=(2, 2 + gap[1]) if n != "ms" else (1, 1 + gap[1]))
            self.rows[key] = w

    def rename(self, key):
        n = simpledialog.askstring("Rename resource", "Name:", initialvalue=self.name_of(key), parent=self.root)
        if n:
            self.s["names"][key] = n.strip()
            save_settings(self.s)
            if key in self.rows:
                self.rows[key]["name"].configure(text=n.strip())

    def set_milestone(self, key, var):
        txt = var.get().replace(",", "").strip()
        if not txt:
            self.s["milestones"].pop(key, None); self.reached.discard(key)
        elif txt.isdigit():
            self.s["milestones"][key] = int(txt)
            self.reached.discard(key)
            if self.values.get(key, -1) >= int(txt):
                self.reached.add(key)       # already past it: don't chime for that
        else:
            var.set(str(self.s["milestones"].get(key, "")))
            return
        save_settings(self.s)
        self.refresh_row(key)

    def is_bar(self, key):
        return self.name_of(key).strip().lower().endswith("bar")

    def rate(self, key):
        h = self.history[key]
        if len(h) < 2 or h[-1][0] - h[0][0] < 60:
            return None
        gained = sum(max(0, b[1] - a[1]) for a, b in zip(h, list(h)[1:]))   # ignore spending
        return gained / ((h[-1][0] - h[0][0]) / 3600)

    def refresh_row(self, key):
        w = self.rows.get(key)
        if not w:
            return
        v = self.values.get(key)
        w["count"].configure(text=f"{v:,}" if v is not None else "–")
        g = self.session_gain.get(key, 0)
        w["gain"].configure(text=f"+{g:,}" if g else "")
        rt = None if self.is_bar(key) else self.rate(key)     # bars only craft in the Refinery
        w["rate"].configure(text=(f"{rt:,.0f}" if rt and rt >= 10 else f"{rt:.1f}") if rt else "")
        ms = self.s["milestones"].get(key)
        if ms is None:
            w["eta"].configure(text="", foreground=MUTED)
        elif key in self.reached or (v is not None and v >= ms):
            w["eta"].configure(text="✔ reached", foreground=GOOD)
        elif v is not None and rt:
            mins = (ms - v) / rt * 60
            w["eta"].configure(text=f"{ms - v:,} to go · ~{self.fmt_mins(mins)}", foreground=MUTED)
        elif v is not None:
            w["eta"].configure(text=f"{ms - v:,} to go", foreground=MUTED)

    @staticmethod
    def fmt_mins(m):
        return f"{m:.0f} min" if m < 90 else f"{m / 60:.1f} h"

    RES_LOG_EVERY = 30            # seconds between rows of data/resources.csv
    RES_KEYS = list(DEFAULT_NAMES)

    def on_gems(self, g, t, wrong_save=False):
        """Gem count (the game's top bar), about once a minute: in the log and data/gems.csv
        (not while the game looks like it's on a different save - see savecheck.py)."""
        old = getattr(self, "gems_last", None)
        self.gems_last = g
        ch = "" if old is None or old == g else f" ({g - old:+,})"
        self.log(f"Gems: {g:,}{ch}")
        if "--no-lock" not in sys.argv and not wrong_save:
            tracker._append(GEMS_CSV, ["time", "gems"], {"time": tracker._ts(t), "gems": g})

    def log_resources(self, vals, t):
        """Every 30 s: your resource totals (coins first) with the run, wave and best wave, in
        data/resources.csv - so coins per hour can be measured against how far your runs get.
        Totals drop when you spend, so income = the sum of the increases between rows."""
        if t - getattr(self, "_res_logged", 0) < self.RES_LOG_EVERY:
            return
        self._res_logged = t
        tr = self.tracker
        keys = self.RES_KEYS + sorted(k for k in vals if k not in self.RES_KEYS)
        row = {"time": tracker._ts(t), "run_id": tr.run_id if tr.wave is not None else "",
               "wave": tr.wave if tr.wave is not None and not tr.dead else "",
               "best_wave": tr.best or "", "build_id": tr.build_id}
        row.update({k: vals.get(k, "") for k in keys})
        tracker._append(RESOURCES_CSV, ["time", "run_id", "wave", "best_wave", "build_id"] + keys, row)

    def on_resources(self, vals, t):
        self.log_resources(vals, t)
        self.ensure_rows(list(vals))
        snow_old = self.values.get("snowflakes")
        self.snow_upgrade_bought = False
        for key, v in vals.items():
            old = self.values.get(key)
            if old is not None and v > old:
                self.session_gain[key] += v - old
            # a drop means you probably spent it. Wait for two more readings to rule out a misread.
            if key in self.drop_watch:
                before, n, low = self.drop_watch[key]
                low = min(low, v)
                if v >= before:
                    del self.drop_watch[key]               # came straight back: it was a misread
                elif n + 1 >= 2:
                    del self.drop_watch[key]
                    self.resource_dropped(key, before - low)
                else:
                    self.drop_watch[key] = (before, n + 1, low)
            elif old is not None and v < old:
                self.drop_watch[key] = (old, 0, v)
            self.values[key] = v
            h = self.history[key]
            h.append((t, v))
            while h and t - h[0][0] > 600:          # rate over the last 10 minutes
                h.popleft()
            ms = self.s["milestones"].get(key)
            if ms is not None and v >= ms and key not in self.reached:
                self.reached.add(key)
                if old is not None and old < ms:
                    self.chime("milestone", f"Milestone: {self.name_of(key)} reached {v:,} (goal {ms:,})")
                    self.notify("milestones", f"{self.name_of(key)}: {v:,}", f"Reached your milestone of {ms:,}.")
            elif ms is not None and v < ms:
                self.reached.discard(key)            # spent below it again: re-arm
            self.refresh_row(key)
        if "snowflakes" in vals and hasattr(self, "lv_vars"):
            self.snowflakes_update(snow_old, vals["snowflakes"])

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

    def clear_warning(self, *kinds):
        changed = False
        for k in kinds:
            changed |= self.warnings.pop(k, None) is not None
        if "stats" in kinds:
            self.drops.clear()
        if changed:
            self.refresh_notice()

    def dismiss_warnings(self):
        if self.warnings:
            self.log("Warnings dismissed.")
        self.warnings.clear()
        self.drops.clear()
        self.refresh_notice()

    def refresh_notice(self):
        if self.warnings:
            txt = "\n".join("⚠ " + t for t in self.warnings.values())
            self.notice.configure(bg=WARN_BG)
            self.notice_lbl.configure(text=txt, bg=WARN_BG, fg="#ffd9a8")
            self.dismiss_btn.state(["!disabled"])
        else:
            self.notice.configure(bg=CARD)
            self.notice_lbl.configure(text="No warnings", bg=CARD, fg=MUTED)
            self.dismiss_btn.state(["disabled"])
        stale = "stats" in self.warnings or "max_health" in self.warnings or "pet" in self.warnings
        self.read_btn.configure(style="Alert.TButton" if stale else "TButton")
        if hasattr(self, "stats_read_btn"):
            self.stats_read_btn.configure(style="Alert.TButton" if stale else "TButton")

    BAR_MIN_DROP = 50                # event bars: smaller drops aren't worth a comment
    COIN_MIN_SPEND = 1000            # no coin upgrade left costs less; smaller "drops" are misreads (often ~560)

    def spendable(self, key):
        """Only coins and bars buy stat upgrades for now. Other resources go down when an upgrade
        starts refining them, and snowflakes are going into snowflake upgrades (spawn/value), which
        don't change your stats - so none of those ask for a stats read."""
        return key == "gems" or self.is_bar(key)

    def save_bar_evidence(self, key):
        """A drop was reported: keep the last ~10 s of resource-bar images (hits/bardrop_*.png, the
        values read in the file name) so a misread can be found and fixed."""
        if TESTING:
            return
        ring = list(self.engine.bar_ring)
        stamp = f"{datetime.datetime.now():%Y%m%d_%H%M%S}"

        def save():
            os.makedirs(HITS, exist_ok=True)
            for i, (t, vals, im) in enumerate(ring):
                cv2.imwrite(os.path.join(HITS, f"bardrop_{stamp}_{key}_{i:02d}_{vals.get(key)}.png"), im)
        threading.Thread(target=save, daemon=True).start()

    def resource_dropped(self, key, amount):
        if not self.spendable(key):
            return
        if key == "gems" and amount < self.COIN_MIN_SPEND:
            return
        if self.is_bar(key) and amount < self.BAR_MIN_DROP:
            return
        self.drops[key] = self.drops.get(key, 0) + amount
        self.log(f"⚠ {self.name_of(key)} went down by {amount:,} - you probably spent some.", "warn")
        self.save_bar_evidence(key)
        parts = [f"{self.name_of(k)} -{v:,}" for k, v in self.drops.items()]
        self.warn("stats", "Resources went down (" + ", ".join(parts) + "). If you bought an upgrade, "
                  "consider refreshing your stats.", log=False)

    # ---------------------------------------------------------- controls
    def toggle_running(self):
        self.engine.set_running(not self.engine.running)
        self.update_running(self.engine.running)

    def update_running(self, on):
        self.start_btn.configure(text="⏸  Pause collecting" if on else "▶  Start collecting")
        self.log("Collector started." if on else "Collector paused.")

    def opts_changed(self):
        self.s["collect_flakes"] = self.v_flakes.get()
        self.s["collect_ores"] = self.v_ores.get()
        self.s["stars_on"] = self.v_stars.get()
        self.s["obs_autostart"] = self.v_obs.get()
        self.s["star_farm_on"] = self.v_sfarm.get()
        self.s["star_farm"] = self.v_sname.get()
        self.engine.dry_run = self.v_dry.get()
        self.s["rainbow_ping"] = self.v_ping.get()
        self.s["toggle_mode"] = {t: k for k, t in TOGGLE_MODES}.get(self.v_mode.get(), "none")
        self.engine.tg_wrong, self.engine.tg_warned = 0, False
        save_settings(self.s)

    def bomber_changed(self):
        self.s["bomber_on"] = self.v_bomber.get()
        self.s["bomb_by_drones"] = self.v_bdrone.get()
        self.s["farm_contracts"] = self.v_contracts.get()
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
        self.s["floor_step"] = {t: k for k, t in FLOOR_STEPS}.get(self.v_step.get(), "off")
        try:
            self.s["bomb_followup_s"] = max(5.0, min(60.0, float(self.v_fu_s.get())))
        except ValueError:
            self.v_fu_s.set(str(int(self.s.get("bomb_followup_s", 12))))
        save_settings(self.s)

    def chores_changed(self):
        self.s["idle_return_on"] = self.v_ret.get()
        self.s["lootbug_on"] = self.v_bug.get()
        self.s["lootbug_buy"] = self.v_bugbuy.get()
        self.s["freebie_on"] = self.v_free.get()
        self.s["enemy_stats_on"] = self.v_enemy.get()
        self.s["enemy_deep_on"] = self.v_deep.get()
        self.s["enemy_deep_images_only"] = self.v_deep_img.get()
        self.s["keep_game_open"] = self.v_keep.get()
        was = self.s.get("barrage_on", False)
        self.s["barrage_on"] = self.v_barr.get()
        for var, key, lo, hi in [(self.v_idle, "idle_return_s", 15, 3600), (self.v_every, "freebie_every_min", 10, 600),
                                 (self.v_barr_every, "barrage_every_min", 1, 600)]:
            try:
                self.s[key] = max(lo, min(hi, int(float(var.get()))))
            except ValueError:
                var.set(str(self.s.get(key)))
        if self.s["barrage_on"] and not was:           # just switched on: first round once you're away
            self.engine.next_barrage = time.time()
        save_settings(self.s)
        self.chore_info()

    def barrage_now(self):
        if self.engine.dry_run or TESTING:
            self.log("Fire now: not in dry-run mode or a test copy (no clicks).")
            return
        self.engine.next_barrage = 0
        self.engine.barrage_force = True
        self.log("Firing all the bombs now (as soon as you're not clicking the game)…")

    def notify_changed(self):
        self.s["notify"] = {k: v.get() for k, v in self.v_notify.items()}
        save_settings(self.s)

    def claim_now(self):
        if self.engine.dry_run or TESTING:
            self.log("Claim now: not in dry-run mode or a test copy (no clicks).")
            return
        self.engine.next_freebie = 0
        self.engine.freebie_force = True
        self.log("Claiming the Store's Freebie now (as soon as you're not clicking the game)…")

    def chore_info(self):
        if not hasattr(self, "chore_lbl"):
            return
        parts = []
        nf = self.engine.next_freebie
        if self.engine.worklock.paused(time.time()):
            parts.append(f"Freebies paused by the work-hours lock until {worklock.when(self.engine.worklock.until)} "
                         f"({self.engine.worklock.why})")
        elif self.s.get("freebie_on", True):
            parts.append(f"Next Store check: {datetime.datetime.fromtimestamp(nf):%H:%M} (when you're away; "
                         "skipped if the Store button shows no freebies banked)")
        if self.s.get("barrage_on", False):
            parts.append(f"Next fire-all-bombs round: {datetime.datetime.fromtimestamp(self.engine.next_barrage):%H:%M} "
                         "(when you're away). Each kind: select it, switch it to Fire All, press Fire All, "
                         "confirm the orange button, switch back to single fire - every press checked on screen")
        if getattr(self, "freebie_last", None):
            parts.append(f"Last Freebie claimed at {datetime.datetime.fromtimestamp(self.freebie_last):%H:%M}")
        if getattr(self, "bugs_looted", 0):
            parts.append(f"Lootbugs looted this session: {self.bugs_looted}")
        parts.append("Nothing in the Store or a lootbug popup is tapped unless it's recognised by its picture; "
                     "the only buy buttons ever tapped are Buy All for a lootbug's Game Speed 2x and Bomb "
                     "Recharge 10x (if ticked). Clicking the game stops any of this right away.")
        self.chore_lbl.configure(text="\n".join(parts))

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
            while True:
                try:
                    item = self.plan_q.get_nowait()
                except queue.Empty:
                    break
                try:
                    self.on_plan(*item)
                except Exception as e:
                    self.report_error("updating the upgrade plan", e)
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
        elif kind == "pets":
            self.on_pets(ev[1])
        elif kind == "snowlevels":
            self.on_snowlevels(ev[1])
        elif kind == "seasonal":
            self.on_seasonal(ev[1])
        elif kind == "stats":
            self.on_stats(ev[1], ev[2], ev[3], ev[4] if len(ev) > 4 else None)
        elif kind == "hud":
            self.on_hud(ev[1], ev[2], ev[3], ev[4] if len(ev) > 4 else None)
        elif kind == "hud_n":
            self.on_hud_n(ev[1], ev[2], ev[3], ev[4])
        elif kind == "resources":
            self.on_resources(ev[1], ev[2])
        elif kind == "gems":
            self.on_gems(ev[1], ev[2], ev[3] if len(ev) > 3 else False)
        elif kind == "new_icon":
            self.order = []                 # force a rebuild with the new icon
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
            self.toggle_lbl.configure(text="The game's drone-pause button is " + (
                "green (drones pause on rainbow floors)" if ev[1] == "green" else "red (drones don't pause)") + ".")
        elif kind == "toggle_wrong":
            want = dict(TOGGLE_MODES).get(self.s.get("toggle_mode"))
            self.chime("toggle", f"Drone toggle is on '{ev[1]}', you wanted '{want}'")
            self.warn("toggle", f"Drone toggle is on '{ev[1]}' - you wanted '{want}'.", log=False)
        elif kind == "enemy_debuff_changed":
            save_settings(self.s)
            self.warn("enemy_debuffs", "A recorded Snow King's stats changed (" + ev[1] + "), so your enemy debuffs "
                      "have probably changed. Enemy stats recording is paused: update the debuff totals on the "
                      "Stats tab and press Save.")
            self.debuff_info()
        elif kind == "enemy_stats":
            r = ev[1]
            self.log(f"Enemy stats recorded: {r['enemy']} on wave {r['wave']} ({r['mode']}) - "
                     f"{r['Max Health']} health, {r['Attack Damage']} attack, {r['Armor']} armor, "
                     f"{r['Crit Chance']} crit x{r['Crit Damage'].rstrip('x')}, {r['Attack Time']}.")
        elif kind == "snow_read":
            if ev[1] < 7:
                self.log(f"Read {ev[1]} of 7 snowflake upgrade levels (the others were unclear and were left as they were).")
        elif kind == "pets_panel":
            self.on_pets_panel(ev[1])
        elif kind == "refinery":
            self.on_refinery(ev[1])
        elif kind == "refinery_failed":
            self.log("Couldn't read the Refinery tab after 3 tries - press Read refinery upgrades to try again.", "warn")
        elif kind == "snow_failed":
            self.log("Couldn't read the Snowflakes tab after 3 tries - press Read snowflake upgrades to try again.", "warn")
        elif kind == "stats_failed":
            self.warn("stats_failed", "Couldn't read your stats after 3 tries. Make sure the event's Fight view "
                                      "is showing, then press Read stats now.")
            self.notify("needs_you", "Obelisk Helper needs you", "Couldn't read your stats - show the event's "
                                                                 "Fight view and press Read stats now.")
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
        logview picks (run ends, gem changes, chimes, problems)."""
        line = f"[{datetime.datetime.now():%H:%M:%S}] {msg}\n"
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

    def on_close(self):
        self.engine.stop_flag = True
        self.engine.ptr.release()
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
    k32.CreateMutexW.restype = wt.HANDLE
    global _mutex
    _mutex = k32.CreateMutexW(None, False, "Local\\ObeliskHelperApp")
    testing = "--no-lock" in sys.argv          # developer test copy: watch only, never clicks
    if k32.GetLastError() == 183 and not testing:
        messagebox.showinfo("Obelisk Helper", "Obelisk Helper is already running.")
        return
    # Block the old standalone scripts while the app runs (they'd fight over the game)
    others = []
    for name, label in [("Local\\IdleObeliskEventCollector", "Event Collector"),
                        ("Local\\RainbowPingIdleObeliskMiner", "Rainbow Ping")]:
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
