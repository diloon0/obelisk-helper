"""The phone app: what it shows, who may look, lockdown, and exactly when it sends a notification.
Pretend helper and pretend Apple; everything written goes to a scratch folder."""
import base64, http.client, json, os, re, sys, tempfile, threading, time, types
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], "--no-lock"]
sys.path[:0] = [HERE, os.path.join(HERE, "tests")]
import app, farming, phone, phone_push, worklock      # noqa: E402
farming.FILE = os.path.join(tempfile.mkdtemp(), "farm_tasks.json")
from test_farming import Pretend, T      # noqa: E402

SUB = {"endpoint": "https://web.push.apple.com/abc", "keys": {"p256dh": "p" * 87, "auth": "a" * 22}}
lock, sent, answer = [False], [], [201]
T0 = time.time()


def apple(sub, data, key, ttl):
    d = json.loads(data)
    sent.append((d["title"], d["body"]))
    if isinstance(answer[0], Exception):
        raise answer[0]
    return answer[0]


def make(**k):
    lock[0], answer[0] = False, 201
    sent.clear()
    logs = []
    p = phone.Phone(tempfile.mkdtemp(), logs.append, locked=lambda t: lock[0], send=apple, **k)
    p.logs = logs
    assert p.push.add(SUB)
    return p


def flush(p):
    while not p.push.jobs.empty():
        p.push.deliver(*p.push.jobs.get())
    out = [t for t, _ in sent]
    sent.clear()
    return out


def helper(**k):
    """What publish() looks at."""
    e = types.SimpleNamespace(running=True, touching=False, status="Running", off_mine_since=None, s={"idle_return_on": True},
                              savecheck=types.SimpleNamespace(held=False), farm=farming.Farm(lambda m: None, path=farming.FILE + "x"))
    e.__dict__.update(k)
    return e


def run(p, e, t, secs, stage="stars", error=False):
    """The helper works for `secs` s; the watcher looks every 3 s. -> (the time then, titles sent)"""
    for i in range(int(secs)):
        if error:
            p.error(t + i)
        if stage != "FROZEN":
            p.publish(t + i, e, stage)
        if i % 3 == 0:
            p.watch.step(t + i)
    return t + int(secs), flush(p)


# --- the list as the phone gets it
g = Pretend()
f = farming.Farm(lambda m: None, path=os.path.join(tempfile.mkdtemp(), "farm.json"))
assert f.summary()["tasks"] == [] and f.summary()["on"] is False
f.set_tasks([T("star", 100, "Aries"), T("vein", 50, "Beach Veins", None, "none", None, "more"), T("gold", 9e12)])
f.start, f.value, f.on = 60, 80, True
s = f.summary()
assert [t["now"] for t in s["tasks"]] == [True, False, False]
assert (s["tasks"][0]["value"], s["tasks"][0]["left"], s["tasks"][0]["part"]) == ("80", "20", .5), s
f.at, f.start, f.value = 1, 1000, 1010
assert (f.summary()["tasks"][1]["left"], f.summary()["tasks"][1]["part"]) == ("40", .2)
f.start = None
assert "part" not in f.summary()["tasks"][1]
f.value = None
assert "value" not in f.summary()["tasks"][1] and "Getting set up" in f.summary()["status"]
f.start, f.value = 1000, 9999
assert f.summary()["tasks"][1]["part"] == 1.0
f.on = False
assert not any(t["now"] for t in f.summary()["tasks"])
f.on, f.finished, f.at = True, True, 2
assert "value" not in f.summary()["tasks"][2] and f.summary()["finished"]
json.dumps(f.summary())

# --- a completed task is told once, a skipped one never
done = []
f = farming.Farm(lambda m: None, path=os.path.join(tempfile.mkdtemp(), "farm.json"))
f.on_done = lambda *a: done.append(a)
f.set_tasks([T("star", 100, "Aries"), T("star", 100, "Virgo"), T("star", 100, "Leo")])
f.switch(True)
f.reached(f.task(), 100)
f.skip()
assert done == [("Aries stars: reach 100", "Next: Virgo stars: reach 100")], done
f.reached(f.task(), 100)
assert len(done) == 2 and done[1][1] == "Next: Virgo stars: reach 100"            # the skipped one gets its turn
f.reached(f.task(), 100)
assert len(done) == 3 and "the list is finished" in done[2][1]

# --- when the list can't go on
class Broken(Pretend):
    unknown = False


f = farming.Farm(lambda m: None, path=os.path.join(tempfile.mkdtemp(), "farm.json"))
f.set_tasks([T("star", 100, "Aries"), T("star", 100, "Virgo")])
f.switch(True)
f.game = Broken()
for _ in range(farming.TRIES):
    f.again(0, "couldn't read it")
assert f.at == 1 and f.marks[0] == "stuck" and f.blocked is None        # it moved on: not a problem
for _ in range(farming.TRIES):
    f.again(0, "couldn't read it")
assert f.finished and f.blocked is None
for _ in range(farming.TRIES):
    f.again(0, "couldn't read it")
assert f.blocked == ("couldn't read it", False)
f.rewind()
assert f.blocked is None
f.game.unknown = True
for _ in range(farming.TRIES):
    f.again(0, "x")
assert f.blocked[1] is True and f.at == 0

# --- notifications: every problem once, at the right time
for name, kw, stage, error, after in (("game", {}, "no window", False, 300), ("game", {}, "no capture", False, 300),
                                      ("game", {}, "no canvas", False, 300), ("menu", {"off_mine_since": 1.0}, "stars", False, 300),
                                      ("errors", {}, "error", True, 300)):
    p = make()
    t, out = run(p, helper(), T0, 20)
    assert not out
    t, out = run(p, helper(**kw), t, after - 10, stage, error)
    assert not out, (name, out)
    t, out = run(p, helper(**kw), t, 20, stage, error)
    assert out == [phone_push.PROBLEMS[name][1]], (name, out)
    t, out = run(p, helper(**kw), t, 7200, stage, error)
    assert not out, ("told twice", name, out)
    t, out = run(p, helper(), t, 200)                          # gone, and later it comes back
    assert not out
    t, out = run(p, helper(**kw), t, after + 10, stage, error)
    assert out == [phone_push.PROBLEMS[name][1]], (name, out)
p = make()                                                     # one that goes away by itself
t, out = run(p, helper(), T0, 5)
for _ in range(5):
    t, out = run(p, helper(), t, 290, "no window")
    assert not out
    t, out = run(p, helper(), t, 5)
    assert not out
e = helper()                                                   # the wrong save: at once (it has paused itself)
e.savecheck.held, e.run_before_hold, e.running = True, True, False
p = make(); t, out = run(p, e, T0, 600); assert out == [phone_push.PROBLEMS["save"][1]], out
e.run_before_hold = False                                      # you had paused it anyway
p = make(); t, out = run(p, e, T0, 600); assert not out
e = helper(); e.farm.blocked = ("couldn't read how much there is", False)
p = make(); t, out = run(p, e, T0, 600); assert out == [phone_push.PROBLEMS["farm"][1]], out
e.farm.blocked = ("the game shows a menu or popup I don't know", True)
p = make(); t, out = run(p, e, T0, 290); assert not out
t, out = run(p, e, t, 20); assert out == [phone_push.PROBLEMS["menu"][1]], out

# frozen
p = make(); t, _ = run(p, helper(), T0, 10)
t, out = run(p, helper(), t, 290, "FROZEN"); assert not out
t, out = run(p, helper(), t, 600, "FROZEN"); assert out == [phone_push.PROBLEMS["frozen"][1]], out
p = make(); t, _ = run(p, helper(running=False), T0, 10)       # frozen while paused
t, out = run(p, helper(), t, 900, "FROZEN"); assert not out
p = make(); t, _ = run(p, helper(off_mine_since=1.0), T0, 10)  # frozen: only that, not what was going on before
t, out = run(p, helper(), t, 900, "FROZEN"); assert out == [phone_push.PROBLEMS["frozen"][1]], out
p = make(); t, _ = run(p, helper(), T0, 10)                    # the PC slept for 8 hours
t, out = run(p, helper(), t + 8 * 3600, 60); assert not out

# not a problem: paused, or you're in the game
for kw in ({"running": False}, {"touching": True}):
    p = make(); t, out = run(p, helper(off_mine_since=1.0, **kw), T0, 2000); assert not out, kw
p = make(); t, out = run(p, helper(running=False), T0, 2000, "no window"); assert not out
e = helper(touching=True); e.farm.blocked = ("x", False)
p = make(); t, out = run(p, e, T0, 2000); assert not out
p = make(); t, out = run(p, helper(off_mine_since=1.0, s={"idle_return_on": False}), T0, 2000); assert not out
# leaving the game with a menu that had been open for long: the 5 minutes start now
p = make(); t, out = run(p, helper(off_mine_since=1.0, touching=True), T0, 1000)
t, out = run(p, helper(off_mine_since=1.0), t, 200); assert not out

# every other thing the helper says: nothing
eng = app.Engine({"stars_on": False})
eng.phone = p = make()
eng.farm.on_done = p.done
for m in ("A rainbow floor is still there after the floor bomber's 3 follow-ups", "A lootbug's popup is still open"):
    eng.emit("needs_you", m)
for m in ("Collected a gift box from the event (4 so far).", "Contract 686 took 18 rainbow floors (307 s). Now 687.",
          "Farming: done - \"x\" (now 5).", "Claimed the Store's Freebie Pack.", "Gems: 5"):
    p.line(m)
assert not flush(p)

# --- lockdown: nothing shown, nothing sent, one notification afterwards
p = make()
p.publish(T0, helper(), "stars")
assert "farm" in p.status(T0)
lock[0] = True
assert p.status(T0) == {"lockdown": True}
for path in ("/subscribe", "/test", "/unsubscribe", "/control", "/list", "/todo", "/x"):
    assert p.order(path, SUB, T0) == (200, {"lockdown": True})
p.done("Aries stars: reach 5", "Next: x"); p.done("Virgo stars: reach 5", "Next: y")
t, out = run(p, helper(), T0, 1000, "no window")
assert not out and not p.push.deliver("late", "one") and not sent
q = phone.Phone(p.folder, print, locked=lambda t: lock[0], send=apple)      # the helper restarts meanwhile
assert q.push.on() and len(q.push.d["held"]) == 2
lock[0] = False
t, _ = run(p, helper(), t, 3, "no window")
p.push.send("x"); flush(p)
p = q; p.publish(t, helper(), "stars"); p.watch.step(t)
n = [p.push.jobs.get_nowait()]
assert p.push.jobs.empty() and n[0][0] == "2 tasks done during lockdown" and "Aries" in n[0][1] and "Virgo" in n[0][1], n
p.watch.step(t + 3); assert not flush(p)
p = make(); lock[0] = True                                     # a problem during lockdown: told afterwards only if it's still there
t, _ = run(p, helper(), T0, 900, "no window"); t, _ = run(p, helper(), t, 100)
lock[0] = False; t, out = run(p, helper(), t, 100); assert not out
lock[0] = True; t, _ = run(p, helper(), t, 900, "no window")
lock[0] = False; t, out = run(p, helper(), t, 100, "no window"); assert out == [phone_push.PROBLEMS["game"][1]], out
# Apple may never keep one into lockdown; and a day off counts as one (the real check)
p = make(); p.push.locked = lambda t: t >= 10_000
assert p.push.ttl(9_000) in range(600, 1001) and p.push.ttl(9_990) == 0 and p.push.ttl(20_000) == 0 and p.push.ttl(-90_000) == phone_push.KEEP_FOR
was, worklock.days_off = worklock.days_off, lambda: {"2026-12-28"}
at = lambda *a: time.mktime((*a, 0, 0, 0, 0, -1))      # noqa: E731
p = phone.Phone(tempfile.mkdtemp(), print, send=apple)
assert "lockdown" not in p.status(at(2026, 12, 28, 10)) and p.status(at(2026, 12, 29, 10)) == {"lockdown": True}
assert "lockdown" not in p.status(at(2026, 12, 29, 17)) and p.push.ttl(at(2026, 12, 29, 7)) <= 3600
worklock.days_off = was

# --- the to-do list goes through the helper's own thread, and is in the status
import farming, threading, todo      # noqa: E402,E401
p = make(); p.farm = farming.Farm(lambda m: None, path=os.path.join(tempfile.mkdtemp(), "f.json"))
assert "error" in p.order("/todo", {"do": "read"}, T0)[1]
p.todo = todo.Todo(lambda m: None, os.path.join(tempfile.mkdtemp(), "t.json"))
threading.Timer(.2, p.farm.do_orders).start()
a = p.order("/todo", {"do": "add", "note": "hello"}, T0)[1]
assert a["ok"] and a["todo"]["items"][0]["note"] == "hello" and p.todo.items[0]["note"] == "hello", a
threading.Timer(.2, p.farm.do_orders).start()
a = p.order("/todo", {"do": "add", "name": "Leo"}, T0)[1]; assert "Leo" in a["error"] and len(a["todo"]["items"]) == 1
p.res_done({"star": {"Leo": ["7"]}}); assert p.todo.counts["Leo"] == 7

# --- sending: a phone that's gone is forgotten, trouble is tried again, only Apple is ever contacted
p = make(); answer[0] = 410
assert p.push.deliver("a", "b") == [] and not p.push.on()
p = make(); answer[0] = OSError("no network")
assert p.push.deliver("a", "b") == ["OSError"] and p.push.on()
waits = []
p.push.send("a", "b"); stop = iter([False, True])
p.push.work(lambda: next(stop), waits.append)
assert waits == list(phone_push.RETRIES) and "couldn't send" in p.logs[-1] and "apple" not in p.logs[-1]
for bad in ("http://web.push.apple.com/a", "https://evil.com/a", "https://web.push.apple.com.evil.com/a", "https://x@evil.com/.push.apple.com",
            "https://127.0.0.1/a", "https://web.push.apple.com:8080/a", 5, None):
    assert not phone_push.good_address({**SUB, "endpoint": bad}), bad
for bad in ({}, {"endpoint": SUB["endpoint"]}, {**SUB, "keys": 5}, {**SUB, "keys": {"p256dh": 1, "auth": 2}}, None):
    assert not phone_push.good_address(bad), bad
for i in range(9):
    p.push.add({**SUB, "endpoint": f"https://web.push.apple.com/{i}"})
assert len(p.push.d["phones"]) == phone_push.MAX_PHONES

# the real encryption: what a phone would open, and what Apple sees
import http_ece, requests      # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec      # noqa: E402
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat      # noqa: E402
mine, auth, calls = ec.generate_private_key(ec.SECP256R1()), os.urandom(16), []
pub = mine.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
real, requests.post = requests.post, lambda url, **k: calls.append((url, k)) or types.SimpleNamespace(status_code=201, headers={}, text="")
p = make(); p.push._send = phone_push._webpush
p.push.d["phones"] = []; assert p.push.add({"endpoint": SUB["endpoint"], "keys": {"p256dh": phone_push.b64(pub), "auth": phone_push.b64(auth)}})
key = p.push.public_key()
assert len(key) == 87 and p.push.public_key() == key and p.push.deliver("Done: Aries", "Next: Virgo") == []
requests.post = real
url, k = calls[0]
h = {a.lower(): str(b) for a, b in k["headers"].items()}
got = json.loads(http_ece.decrypt(k["data"], private_key=mine, auth_secret=auth, version="aes128gcm"))
assert got["title"] == "Done: Aries" and b"Aries" not in k["data"] and url == SUB["endpoint"]
assert h["urgency"] == "high" and 0 < int(h["ttl"]) <= phone_push.KEEP_FOR and key in h["authorization"]
claims = h["authorization"].split("t=")[1].split(",")[0].split(".")[1]
claims = json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))
assert claims["aud"] == "https://web.push.apple.com" and claims["sub"] == phone_push.CONTACT and claims["exp"] - time.time() < 86400, claims

# --- what's shown: the day's gems, the few log lines that matter, never the lock
p = make()
p.gems(100, at(2026, 12, 24, 10)); p.gems(150, at(2026, 12, 24, 11))
p.publish(T0, helper(), "stars"); assert p.status(T0)["gems"] == {"now": 150, "today": 50}
p.gems(170, at(2026, 12, 25, 1)); assert p.status(T0)["gems"] == {"now": 170, "today": 0}
csvf = os.path.join(p.folder, "gems.csv")
open(csvf, "w").write("time,gems\n2026-12-23 23:59:00,5\n2026-12-24 00:01:00,40\n2026-12-24 09:00:00,60\n")
p.first_gems(csvf, at(2026, 12, 24, 10)); p.gems(90, at(2026, 12, 24, 10)); assert p.status(T0)["gems"]["today"] == 50
for m in ("Work-hours lock: something", "Freebies are paused by the work-hours lock until 4 PM.", "Rainbow floor spotted.", "Gems: 5", "Error: x",
          "Phone: sent \"x\"."):
    p.line(m)
assert not p.events
p.line("Farming: next, \"x\"."); p.line("Farming: stuck on \"x\": y. Moving on.")
assert len(p.events) == 2 and len(phone.Phone(p.folder, print).events) == 2
assert [e["text"][:15] for e in p.status(T0)["events"]] == ["Farming: stuck ", "Farming: next, "]
assert p.status(T0 + 100)["frozen"] and not p.status(T0 + 5)["frozen"]
assert make().status(T0) == {"starting": True}

# --- the web server: only Dylan's own account through Tailscale
p = make(); p.who = ("pc.example.ts.net", "dylan@example.com"); p.publish(time.time(), helper(), "stars")
p.server = phone.Server(("127.0.0.1", 0), phone.Request); p.server.phone = p
threading.Thread(target=p.server.serve_forever, daemon=True).start()
OK = {"Host": "pc.example.ts.net", "Tailscale-User-Login": "Dylan@example.com"}


def ask(path, headers=OK, method="GET", body=None):
    c = http.client.HTTPConnection("127.0.0.1", p.server.server_address[1], timeout=5)
    c.request(method, path, body, headers)
    r = c.getresponse()
    out = r.status, r.read(), r.headers
    c.close()
    return out


names = re.findall(r"^(?:async )?(?:function|const|let) (.+?)(?:\(| =>|;?$)", open(os.path.join(HERE, "phone", "app.js"), encoding="utf-8").read(), re.M)
names = [m for d in names for m in (re.findall(r"(?:^|, )([A-Za-z]\w*)(?= = |$)", d))]
assert len(names) > 40 and len(names) == len(set(names)), [n for n in names if names.count(n) > 1]      # one name twice: the page is dead
for path in ("/", "/app.js", "/style.css", "/sw.js", "/manifest.webmanifest", "/icon-180.png", "/icon-192.png", "/icon-512.png", "/?x=1"):
    code, body, h = ask(path)
    assert code == 200 and body and h["Cache-Control"] == "no-store" and "default-src 'self'" in h["Content-Security-Policy"], path
assert json.loads(ask("/status")[1])["mode"] == "running" and len(json.loads(ask("/key")[1])["key"]) == 87
for bad in ({}, {**OK, "Host": "evil.com"}, {"Host": OK["Host"]}, {**OK, "Tailscale-User-Login": "someone@else.com"}, {**OK, "Host": "127.0.0.1"}):
    for path in ("/", "/status", "/key"):
        assert ask(path, bad)[0] == 403, (bad, path)
for path in ("/../settings.json", "/data/phone.json", "/phone.py", "/icon-1.png", "/..%2fsettings.json"):
    assert ask(path)[0] == 404, path
POST = {**OK, "Origin": "https://pc.example.ts.net"}
assert ask("/test", OK, "POST", "{}")[0] == 403 and ask("/test", {**OK, "Origin": "https://evil.com"}, "POST", "{}")[0] == 403
assert ask("/test", POST, "POST", "{}")[0] == 200 and flush(p) == ["It works"]
for body in ("{", "[]", "5", "[" * 3000, b"\xff\xfe"):
    assert ask("/subscribe", POST, "POST", body)[0] == 400, body
assert ask("/subscribe", POST, "POST", "x" * 5000)[0] == 413 and ask("/nothing", POST, "POST", "{}")[0] == 404
assert ask("/subscribe", POST, "POST", json.dumps({**SUB, "endpoint": "https://evil.com/a"}))[0] == 400
assert ask("/unsubscribe", POST, "POST", json.dumps(SUB))[0] == 200 and not p.push.on() and ask("/test", POST, "POST", "{}")[0] == 400
assert ask("/subscribe", POST, "POST", json.dumps(SUB))[0] == 200 and p.push.on()
lock[0] = True
assert json.loads(ask("/status")[1]) == json.loads(ask("/key")[1]) == json.loads(ask("/test", POST, "POST", "{}")[1]) == {"lockdown": True}
lock[0] = False
t0 = time.perf_counter()
for _ in range(200):
    ask("/status")
ms = (time.perf_counter() - t0) * 5
p.server.shutdown()

# --- Tailscale's answer
run_ = lambda out: lambda *a, **k: types.SimpleNamespace(stdout=out)      # noqa: E731
good = {"Self": {"DNSName": "PC.x.ts.net.", "UserID": 7}, "User": {"7": {"LoginName": "Dylan@x.com"}}}
assert phone.owner(run_(json.dumps(good))) == ("pc.x.ts.net", "dylan@x.com")
for bad in ("", "{}", "null", json.dumps({**good, "User": {}})):
    assert phone.owner(run_(bad)) is None

# --- trouble in the phone part never reaches the helper; a test copy starts nothing
eng = app.Engine({"stars_on": False})
assert not eng.phone.write and eng.farm.on_done == eng.phone.done
rounds = []
eng.replay = types.SimpleNamespace(add_tick=lambda *a: None)
def tick(now):      # noqa: E302
    rounds.append(now)
    if len(rounds) == 2:
        raise ValueError("pretend")
    eng.stop_flag = len(rounds) >= 4


eng.tick, eng.ptr.release = tick, lambda: None
app.time = types.SimpleNamespace(**{**vars(time), "sleep": lambda s: None})
eng.phone.publish = lambda *a: 1 / 0
eng.run()
app.time = time
logs = []
while not eng.events.empty():
    logs.append(eng.events.get())
assert len(rounds) == 4 and sum("Phone: couldn't pass on" in str(x) for x in logs) == 1 and eng.phone.errors
assert not [x for x in threading.enumerate() if x.name.startswith("phone-")]
print(f"the phone app: all right ({ms:.1f} ms per question)")
