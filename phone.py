"""The phone app: a small private web page that shows how the helper is getting on.

  helper -> this file, on this PC only (127.0.0.1) -> Tailscale Serve -> the iPhone

The helper hands over a finished copy of its status about once a second (publish). Questions only ever read that
copy: they can't slow the helper down or look at the game. The phone can change two things. The farming list: that's
handed to the helper's own thread, which checks it and does it between two rounds (phone_list.py). And start / pause and
a fixed list of settings: those are handed to the window, which uses its own switches (phone_controls.py).
The page itself is in phone/.

Who may look: only what comes through Tailscale from the account this PC is signed in with. During work-lock
hours every question is answered with "lockdown" and nothing else. Notifications: phone_push.py.
Setting it up: "The phone app" in DESKTOP_SETUP.md.
"""
import collections, csv, datetime, http.server, json, os, re, socketserver, subprocess, threading, time, zlib
import phone_controls, phone_list, phone_push, worklock

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "phone")
PORT = 47821
TAILSCALE = r"C:\Program Files\Tailscale\tailscale.exe"
EVERY = 1.0                       # s between copies of the status
RES_PATIENCE = 60.0               # s for the helper to get round to reading the resources
PATIENCE = 20.0                   # s to wait for the helper to finish what it's doing before a change of the list is dropped
WINDOW_PATIENCE = 6.0             # the same for the window (it looks about 7 times a second)
FILES = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"),
         "/style.css": ("style.css", "text/css; charset=utf-8"), "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
         "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
         **{f"/icon-{n}.png": (f"icon-{n}.png", "image/png") for n in (180, 192, 512)}}
MAX_BODY = 4096

# the log lines worth seeing on the phone; everything else stays out (above all anything about the lock)
EVENTS = re.compile("|".join([
    r"^Farming: (done|next|skipped|list finished|instructions received|from the phone|you spent)", r"^Farming: .*(stuck on|hasn't moved for)",
    r"^Contract [\d,]+ took ", r"^Collected a gift box", r"^Claimed ", r"^Caught a super star",
    r"^Helper (started|paused)\.", r"^From the phone: ", r"^To do: (bought|.*Nothing more is bought)", r"^The game (was closed|is back|still isn't open)"]))


def page_version():
    """Changes when the page does: an app that's still open then loads itself anew."""
    c = 0
    for name in ("index.html", "app.js", "style.css"):
        with open(os.path.join(PAGE, name), "rb") as f:
            c = zlib.crc32(f.read(), c)
    return f"{c:08x}"


def owner(run=subprocess.run):
    """(this PC's name in Tailscale, the account it's signed in with), or None if Tailscale isn't ready."""
    try:
        r = run([TAILSCALE, "status", "--json"], capture_output=True, timeout=15, creationflags=0x08000000)
        d = json.loads(r.stdout)
        me = d["Self"]
        host, login = me["DNSName"].rstrip(".").lower(), d["User"][str(me["UserID"])]["LoginName"].lower()
        return (host, login) if host and login else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        return None


class Phone:
    def __init__(self, folder, log=print, gems_csv=None, locked=worklock.in_hours, write=True, send=None):
        self.folder, self.log, self.locked, self.write = folder, log, locked, write
        self.push = phone_push.Push(os.path.join(folder, "phone.json"), locked, log, write=write,
                                    **({"send": send} if send else {}))
        self.watch = phone_push.Watch(self.push)
        self.farm, self.page = None, page_version()
        self.todo = None                                     # the to-do list (todo.Todo)
        self.closed, self.open_asked = None, False           # waiting.py: closed with the pink button, {"since", "used", "opening"}
        self.window = None                                   # hands a job to the window's thread: job(app)
        self.res_ask, self.res_error, self.res = 0.0, "", {"at": 0, "tabs": {}}       # the Resources window, read when asked
        self.res_file = os.path.join(folder, "phone_resources.json")
        try:
            with open(self.res_file, encoding="utf-8") as f:
                d = json.load(f)
            self.res = {"at": float(d["at"]), "tabs": dict(d["tabs"])}
        except (OSError, ValueError, TypeError, KeyError):
            pass
        self.copy, self.next, self.errors, self.stopping = None, 0.0, None, False
        self.warnings, self.events, self.who, self.server = [], collections.deque(maxlen=40), None, None
        self.gem_now = self.gem_first = self.gem_day = None
        self.events_file = os.path.join(folder, "phone_events.json")
        try:
            with open(self.events_file, encoding="utf-8") as f:
                self.events.extend((float(t), str(x)) for t, x in json.load(f))
        except (OSError, ValueError, TypeError):
            pass
        self.first_gems(gems_csv)

    # ---------------------------------------------------------------- from the helper
    def first_gems(self, path, now=None):
        """Today's first gem count, so a restart doesn't start the day's change over."""
        day = f"{datetime.datetime.fromtimestamp(now or time.time()):%Y-%m-%d}"
        try:
            with open(path, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    if (r.get("time") or "").startswith(day) and (r.get("gems") or "").isdigit():
                        self.gem_first, self.gem_day = int(r["gems"]), day
                        return
        except (OSError, TypeError, csv.Error):
            pass

    def gems(self, g, t):
        day = f"{datetime.datetime.fromtimestamp(t):%Y-%m-%d}"
        if day != self.gem_day:
            self.gem_first, self.gem_day = g, day
        self.gem_now = g
        if self.todo:
            self.todo.count("Gems", g)

    def line(self, text, now=None):
        """Every log line passes by here; the few worth seeing are kept."""
        if not EVENTS.search(text):
            return
        self.events.append((time.time() if now is None else now, text[:200]))
        if self.write:
            try:
                with open(self.events_file + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(list(self.events), f)
                os.replace(self.events_file + ".tmp", self.events_file)
            except OSError:
                pass

    def res_done(self, tabs, error="", now=None):
        """The helper has read the Resources window (or couldn't: then the last numbers stay)."""
        if tabs:
            if self.todo:
                self.todo.count_table(tabs)
            self.res = {"at": time.time() if now is None else now, "tabs": tabs}
            if self.write:
                try:
                    with open(self.res_file + ".tmp", "w", encoding="utf-8") as f:
                        json.dump(self.res, f)
                    os.replace(self.res_file + ".tmp", self.res_file)
                except OSError:
                    pass
        self.res_ask, self.res_error = 0.0, error

    def error(self, now):
        """The helper's round failed. Lasting: again and again, never 30 s without one."""
        first, last = self.errors or (now, now)
        self.errors = (first if now - last < 30 else now, now)

    def publish(self, now, eng, stage):
        """From the helper's own thread after every round; does something about once a second."""
        if now < self.next and now > self.next - 5:
            return
        self.next = now + EVERY
        if self.res_ask and now - self.res_ask > RES_PATIENCE:
            self.res_done(None, "The helper didn't get round to it. Please try again.")
        held = eng.savecheck.held
        mode = ("stopped" if held else "paused" if not eng.running else "lost" if stage in LOST else
                "ingame" if eng.touching else "running")
        self.watch.update(now, self.problems(now, eng, stage), eng.running)
        self.copy = {"beat": now, "mode": mode, "status": eng.status, "farm": self.farm_copy(eng.farm), "controls": self.controls(eng),
                     "todo": self.todo.view() if self.todo else None}

    @staticmethod
    def controls(eng):
        s = eng.s
        soon = {"freebie": s.get("freebie_on", True) and getattr(eng, "next_freebie", 0), "bombs": s.get("barrage_on", False) and getattr(eng, "next_barrage", 0)}
        return {"running": eng.running, "held": eng.savecheck.held, "values": phone_controls.values(s), "next": {k: v or 0 for k, v in soon.items()}}

    @staticmethod
    def farm_copy(farm):
        return {**farm.summary(), "rev": phone_list.rev(farm)}

    def problems(self, now, eng, stage):
        """What's stopping the helper at this moment -> {name of phone_push.PROBLEMS: text}."""
        p = {}
        if eng.savecheck.held and getattr(eng, "run_before_hold", True):
            p["save"] = "The helper has stopped tapping. Load your cloud save, or press Start if this save is right."
        if not eng.running:                                  # paused by you: nothing is a problem
            return p
        if stage in LOST:
            p["game"] = LOST[stage]
        elif getattr(eng, "gains_failed", 0) > 2:
            p["menu"] = "The game opened with its Offline Gains window and ignores its button. Closing Google Play Games and opening the game again helps."
        elif not eng.touching:
            off = eng.off_mine_since is not None and eng.s.get("idle_return_on", True)
            why, wait = eng.farm.blocked or ("", False)
            if off or wait:
                p["menu"] = "A menu or popup is open that the helper can't close."
            if why and not wait:
                p["farm"] = why[0].upper() + why[1:] + "."
        if self.errors and now - self.errors[1] < 30:
            p["errors"] = "The same thing goes wrong again and again. The log on the desktop says what."
        elif self.errors:
            self.errors = None
        return p

    def done(self, title, then):
        self.watch.done(title, then, time.time())

    # ---------------------------------------------------------------- for the phone
    def status(self, now):
        if self.locked(now):
            return {"lockdown": True}
        if self.closed is not None:
            return {"closed": self.closed, "now": now, "page": self.page}
        c = self.copy
        if not c:
            return {"starting": True}
        change = self.gem_now - self.gem_first if None not in (self.gem_now, self.gem_first) else None
        return {**c, "now": now, "page": self.page, "res": {"at": self.res["at"], "asked": bool(self.res_ask), "error": self.res_error}, "frozen": now - c["beat"] > phone_push.NO_BEAT,
                "gems": {"now": self.gem_now, "today": change}, "warnings": list(self.warnings),
                "events": [{"t": t, "text": x} for t, x in reversed(list(self.events))]}

    def allowed(self, headers):
        """Only this PC's own Tailscale account, through Tailscale."""
        return bool(self.who and (headers.get("Host") or "").lower().split(":")[0] == self.who[0]
                    and (headers.get("Tailscale-User-Login") or "").lower() == self.who[1])

    def order(self, path, d, now):
        """What the page may send. -> (code, answer)"""
        if self.locked(now):
            return 200, {"lockdown": True}
        if path == "/open":
            self.open_asked = self.closed is not None        # (already open: nothing to do)
            return 200, {"ok": True}
        if self.closed is not None and path in ("/list", "/todo", "/control", "/resources"):
            return 200, {"error": "The helper is closed."}
        if path == "/list":
            return 200, self.change(d)
        if path == "/todo":
            return 200, self.plan(d)
        if path == "/control":
            return 200, self.control(d)
        if path == "/resources":
            if not self.res_ask:
                self.res_ask, self.res_error = now, ""
            return 200, {"ok": True}
        if path == "/subscribe":
            return (200, {"ok": True}) if self.push.add(d) else (400, {"error": "not an iPhone's address"})
        if path == "/unsubscribe":
            self.push.remove(d.get("endpoint"))
            return 200, {"ok": True}
        if path == "/test":
            if not self.push.on():
                return 400, {"error": "notifications are off"}
            self.push.send("It works", "This is a test from the Obelisk Helper.")
            return 200, {"ok": True}
        return 404, {"error": "no such thing"}

    def change(self, d):
        """Have the helper's thread change the farming list."""
        return self.hand_over(lambda job: self.farm.order("call", job), phone_list.apply, d, "farm", self.farm_copy, PATIENCE)

    def plan(self, d):
        """Have the helper's thread change the to-do list."""
        if not self.todo:
            return {"error": "The helper is still starting. Please try again."}
        return self.hand_over(lambda job: self.farm.order("call", job), self.todo.apply, d, "todo", lambda farm: self.todo.view(), PATIENCE)

    def control(self, d):
        """Have the window start, pause or change a setting."""
        if not self.window:
            return {"error": "The helper is still starting. Please try again."}
        return self.hand_over(self.window, phone_controls.apply, d, "controls", lambda app: self.controls(app.engine), WINDOW_PATIENCE)

    def hand_over(self, give, apply, d, part, copy, patience):
        """Have another thread do apply(its thing, d), and wait for the answer, which carries that part of the status as
        it is afterwards. Too late = it isn't done at all."""
        out, ready, mine = {}, threading.Event(), threading.Lock()

        def job(thing):
            with mine:
                if ready.is_set():
                    return                                       # the phone has been told it didn't work
                try:
                    if self.locked(time.time()):
                        out["lockdown"] = True
                        return
                    try:
                        out["ok"] = apply(thing, d)
                    except phone_list.Refused as e:
                        out["error"] = str(e)
                    except Exception as e:
                        out["error"] = "That didn't work. The log on the desktop says why."
                        thing.log(f"Phone: couldn't do that ({part}): {e!r}")
                    out[part] = copy(thing)
                    if self.copy:
                        self.copy = {**self.copy, part: out[part]}
                    self.next = 0.0                              # a fresh copy right away: the page asks again in a moment
                finally:
                    ready.set()
        give(job)
        if not ready.wait(patience):
            with mine:
                if not ready.is_set():
                    ready.set()
                    out["error"] = "The helper is busy right now, so nothing was changed. Please try again."
        return out

    # ---------------------------------------------------------------- running
    def start(self, port=PORT):
        for name, job in (("phone-server", lambda: self.serve(port)), ("phone-push", lambda: self.push.work(lambda: self.stopping)),
                          ("phone-watch", self.look_after)):
            threading.Thread(target=self.guard, args=(name, job), daemon=True, name=name).start()

    def guard(self, name, job):
        """Trouble here never touches the rest of the helper: note it and start that part again."""
        while not self.stopping:
            try:
                return job()
            except Exception as e:
                self.log(f"Phone: {name} had a problem ({e!r}) - trying again in a minute.")
                for _ in range(60):
                    if self.stopping:
                        return
                    time.sleep(1)

    def look_after(self):
        while not self.stopping:
            time.sleep(3)
            self.watch.step(time.time())

    def serve(self, port):
        while not self.who and not self.stopping:            # Tailscale may still be starting
            self.who = owner()
            if not self.who:
                time.sleep(20)
        if self.stopping:
            return
        self.server = Server(("127.0.0.1", port), Request)
        self.server.phone = self
        with self.server:
            self.server.serve_forever(poll_interval=0.5)

    def stop(self):
        self.stopping = True
        if self.server:
            threading.Thread(target=self.server.shutdown, daemon=True).start()


LOST = {"no window": "The game is closed.", "no capture": "The game is minimised.",
        "no canvas": "The helper can't find the game's picture on the screen."}


class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads, allow_reuse_address = True, False        # (True would let a second helper share the port on Windows)

    def handle_error(self, request, client_address):
        pass                                                 # the phone hung up halfway


class Request(http.server.BaseHTTPRequestHandler):
    server_version, sys_version, timeout = "ObeliskHelper", "", 10

    def log_message(self, *a):
        pass

    def answer(self, code, body, kind="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                     ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                     ("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        ph, path = self.server.phone, self.path.split("?")[0]
        if not ph.allowed(self.headers):
            return self.answer(403, {"error": "not allowed"})
        if path in FILES:
            name, kind = FILES[path]
            with open(os.path.join(PAGE, name), "rb") as f:
                return self.answer(200, f.read(), kind)
        if path == "/status":
            return self.answer(200, ph.status(time.time()))
        if path == "/resources":
            return self.answer(200, {"lockdown": True} if ph.locked(time.time()) else ph.res)
        if path == "/choices":
            return self.answer(200, {"lockdown": True} if ph.locked(time.time()) else phone_list.choices())
        if path == "/paid":
            return self.answer(200, {"lockdown": True} if ph.locked(time.time()) else ph.todo.choices() if ph.todo else {})
        if path == "/controls":
            return self.answer(200, {"lockdown": True} if ph.locked(time.time()) else phone_controls.layout())
        if path == "/key":
            return self.answer(200, {"lockdown": True} if ph.locked(time.time()) else {"key": ph.push.public_key()})
        self.answer(404, {"error": "no such page"})

    do_HEAD = do_GET

    def do_POST(self):
        ph = self.server.phone
        if not ph.allowed(self.headers) or self.headers.get("Origin", "").lower() != f"https://{ph.who[0]}":
            return self.answer(403, {"error": "not allowed"})      # (Origin: not from some other website's page)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 <= n <= MAX_BODY:
                return self.answer(413, {"error": "too big"})
            d = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(d, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self.answer(400, {"error": "not readable"})
        self.answer(*ph.order(self.path, d, time.time()))
