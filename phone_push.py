"""Notifications on Dylan's iPhone, and when to send one.

Only two kinds (Dylan, Dec 24):
  - a task in the farming list is completed;
  - something is stopping the helper from working (PROBLEMS). Anything it gets past by itself isn't one.
During work-lock hours nothing is sent. What was completed then is told in one notification afterwards.

They're standard web notifications: encrypted here, passed on by Apple (which can't read them), shown by
phone/sw.js. The keys and the phone's address are in data/phone.json.
"""
import base64, json, os, queue, threading, time
from urllib.parse import urlsplit

CONTACT = "mailto:obelisk-helper@example.com"     # the standard wants some contact; deliberately nobody's real address
KEEP_FOR = 4 * 3600                               # s that Apple keeps a notification for a phone that's off
RETRIES = (0, 5, 30, 120)                         # s before each try
MAX_PHONES = 4

# what stops the helper -> (s it must have lasted, title)
PROBLEMS = {"game": (300, "The game isn't running"),
            "menu": (300, "The game is stuck on a menu"),
            "save": (0, "Stopped: the game may be on a different save"),
            "farm": (0, "The farming list can't go on"),
            "errors": (300, "The helper keeps failing"),
            "frozen": (300, "The helper is frozen")}
CLEAR = 60.0                                      # s a problem must be gone before it can be told again
NO_BEAT = 30.0                                    # s without a sign of life: what's known about the rest is old


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def good_address(sub):
    """Is this a notification address that an iPhone gives out? (Nothing else is ever contacted.)"""
    try:
        u, k = urlsplit(sub["endpoint"]), sub["keys"]
        return (u.scheme == "https" and u.port in (None, 443) and not u.username
                and (u.hostname or "").endswith(".push.apple.com") and len(sub["endpoint"]) < 1000
                and all(isinstance(k[n], str) and 10 < len(k[n]) < 200 for n in ("p256dh", "auth")))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _webpush(sub, data, key, ttl):
    """-> the answer's status code."""
    from pywebpush import webpush, WebPushException
    try:
        return webpush(sub, data, vapid_private_key=key, vapid_claims={"sub": CONTACT}, ttl=ttl, timeout=15,
                       headers={"Urgency": "high"}).status_code
    except WebPushException as e:
        code = getattr(e.response, "status_code", None)
        if code is None:
            raise
        return code


class Push:
    """Keeps the phones' addresses and sends to them, in its own thread."""

    def __init__(self, path, locked, log=print, send=_webpush, write=True):
        self.path, self.locked, self.log, self._send, self.write = path, locked, log, send, write
        self.lock, self.jobs = threading.Lock(), queue.Queue()
        self.d = {"key": None, "public": None, "phones": [], "held": []}
        try:
            with open(path, encoding="utf-8") as f:
                self.d.update(json.load(f))
        except (OSError, ValueError):
            pass

    def save(self):
        if not self.write:
            return
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(self.d, f, indent=1)
        os.replace(self.path + ".tmp", self.path)

    def public_key(self):
        with self.lock:
            if not self.d["key"]:
                from cryptography.hazmat.primitives.asymmetric import ec
                from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
                k = ec.generate_private_key(ec.SECP256R1())
                self.d["key"] = b64(k.private_numbers().private_value.to_bytes(32, "big"))
                self.d["public"] = b64(k.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))
                self.save()
            return self.d["public"]

    def add(self, sub):
        if not good_address(sub):
            return False
        sub = {"endpoint": sub["endpoint"], "keys": {n: sub["keys"][n] for n in ("p256dh", "auth")}}
        with self.lock:
            rest = [s for s in self.d["phones"] if s["endpoint"] != sub["endpoint"]]
            self.d["phones"] = (rest + [sub])[-MAX_PHONES:]
            self.save()
        return True

    def remove(self, endpoint):
        with self.lock:
            self.d["phones"] = [s for s in self.d["phones"] if s["endpoint"] != endpoint]
            self.save()

    def on(self):
        return bool(self.d["phones"])

    def hold(self, text):
        """Completed during work-lock hours: for the one notification afterwards."""
        with self.lock:
            self.d["held"] = (self.d["held"] + [text])[-50:]
            self.save()

    def take_held(self):
        with self.lock:
            held, self.d["held"] = self.d["held"], []
            if held:
                self.save()
            return held

    def ttl(self, now):
        """How long Apple may keep it: never into work-lock hours. 0 = don't send."""
        if self.locked(now):
            return 0
        for s in range(300, KEEP_FOR + 1, 300):
            if self.locked(now + s):
                return s - 300
        return KEEP_FOR

    def send(self, title, body=""):
        if self.on():
            self.jobs.put((title, body))

    def deliver(self, title, body, now=None):
        """One try for every phone. -> the phones that should be tried again."""
        now = time.time() if now is None else now
        ttl, again = self.ttl(now), []
        if not ttl:
            return again
        data = json.dumps({"title": title[:120], "body": body[:600], "until": int(now + ttl)})
        for sub in list(self.d["phones"]):
            try:
                code = self._send(sub, data, self.d["key"], ttl)
            except Exception as e:
                code = type(e).__name__
            if code in (404, 410):                       # the app was removed from that phone
                self.remove(sub["endpoint"])
                self.log("Phone: a phone doesn't take notifications any more - forgot it.")
            elif not (isinstance(code, int) and code < 300):
                again.append(code)
        return again

    def work(self, stopping, sleep=time.sleep):
        while not stopping():
            try:
                title, body = self.jobs.get(timeout=1)
            except queue.Empty:
                continue
            bad = []
            for wait in RETRIES:
                sleep(wait)
                bad = self.deliver(title, body)
                if not bad:
                    break
            self.log(f"Phone: couldn't send a notification ({bad[0]})." if bad else f"Phone: sent \"{title}\".")


class Watch:
    """What's stopping the helper right now, since when, and what has been told."""

    def __init__(self, push):
        self.push, self.lock = push, threading.Lock()
        self.on = {}                    # problem -> [since, text]
        self.told, self.gone = set(), {}
        self.beat, self.working, self.last = None, False, None

    def update(self, now, problems, working):
        """From the helper's own thread, about once a second. problems = {name: text}; working = it's meant to run."""
        with self.lock:
            self.beat, self.working = now, working
            self._set(now, problems, [k for k in PROBLEMS if k != "frozen"])

    def _set(self, now, problems, names):
        for k in names:
            if k in problems:
                self.on.setdefault(k, [now, ""])[1] = problems[k]
                self.gone.pop(k, None)
            else:
                self.on.pop(k, None)
                if k in self.told and now - self.gone.setdefault(k, now) >= CLEAR:
                    self.told.discard(k)
                    self.gone.pop(k)

    def due(self, now):
        """The problems that have lasted long enough: [(name, title, text)]."""
        with self.lock:
            if self.last is not None and not 0 <= now - self.last < 60:      # the PC was asleep: count from now
                self.beat = self.beat and now
                for v in self.on.values():
                    v[0] = now
            self.last = now
            if self.beat is None:
                return []
            quiet = now - self.beat
            frozen = {"frozen": "It hasn't done anything for a while. Restarting it should help."}
            if quiet > NO_BEAT and self.working:
                self._set(self.beat, frozen, ["frozen"])
            else:
                self._set(now, {}, ["frozen"])
            names = ["frozen"] if quiet > NO_BEAT else list(PROBLEMS)
            return [(k, PROBLEMS[k][1], self.on[k][1]) for k in names if k in self.on and now - self.on[k][0] >= PROBLEMS[k][0]]

    def done(self, title, then, now):
        """A task was completed."""
        if self.push.locked(now):
            self.push.hold(title)
        else:
            self.push.send("Done: " + title, then)

    def step(self, now):
        """Every few seconds: tell what's new."""
        due = self.due(now)
        if self.push.locked(now):
            return
        new = [p for p in due if p[0] not in self.told]
        held = self.push.take_held()
        with self.lock:
            self.told |= {p[0] for p in new}
        if held:
            lines = [f"Done: {t}" for t in held] + [t for _, t, _ in new]
            self.push.send(f"{len(held)} task{'s' * (len(held) != 1)} done during lockdown", "\n".join(lines))
        else:
            for _, title, text in new:
                self.push.send(title, text)
