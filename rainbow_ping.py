"""Rainbow Ping - plays a sound when Idle Obelisk Miner spawns a rainbow floor.

Read-only: it only captures pixels from the game window (works even if the
window is covered by other windows, but NOT if it is minimized). It never
touches the game itself.

Rainbow detection: measures how much of the mining field is vivid colour other
than the floor's dominant hue (the rainbow stars). Golden floors are a single
green tint, so they stay quiet. Each alert saves a screenshot to ./hits/.

Toggle check: on start it asks which "Drones Paused on ..." setting you intend,
then reads that label in the game and sounds a low warning tone if it shows a
different setting. Label images live in ./templates/.

Usage:
  python rainbow_ping.py                  ask for the mode, then watch
  python rainbow_ping.py --mode rainbow   skip the question (rainbow | g_rainbow | golden | none)
  python rainbow_ping.py --test           play the rainbow ping and exit
  python rainbow_ping.py --test-warning   play the wrong-setting warning and exit
  python rainbow_ping.py --learn NAME     save the label currently shown as template NAME
  python rainbow_ping.py --verbose        print readings every check
"""
import ctypes, ctypes.wintypes as wt, sys, time, os, winsound, datetime
import numpy as np
from PIL import Image, ImageFilter

# ---- tunables -------------------------------------------------------------
WINDOW_TITLE = "Idle Obelisk Miner"
CHECK_EVERY = 0.75          # seconds between captures
HUE_BINS = 12
BIN_MIN_FRACTION = 0.003    # a hue band counts as "lit" above 0.3% of the field
# Measured: normal floor mass ~1.5% / 3 bands, golden ~1.1% / 2, rainbow ~12.5% / 8
MASS_MIN = 5.0              # % of field that is vivid AND not the floor's dominant hue
LIT_MIN = 6                 # number of lit hue bands
CONFIRM = 4                 # consecutive hits required (~3 s; drones pause on rainbow so it persists)
COOLDOWN = 45               # seconds before another alert can fire
REPEAT_PINGS = 3            # ping this many times per alert
WRONG_CONFIRM = 7           # consecutive wrong-setting reads before warning (~5 s)
WRONG_REPEAT = 60           # seconds between repeated wrong-setting warnings
MATCH_MIN = 0.80            # label similarity needed to count as a match (0..1)
# Layout is measured on a reference game canvas 1089 px wide whose top-left was at (149, 63).
# The game scales its left panel with canvas width, anchored at the canvas's top-left.
REF_W, REF_X0, REF_Y0 = 1089, 149, 63
FIELD = (150, 135, 600, 505)        # mining field
HEADER = (300, 537, 392, 548)       # "Drones Paused on"
LINE = (300, 548, 392, 561)         # "Rainbow Floors" / "G.Rainbow Floors" / "Golden Floors"
MODES = {"rainbow": "Rainbow Floors", "g_rainbow": "G. Rainbow Floors", "golden": "Golden Floors"}
# ---------------------------------------------------------------------------

HERE = os.path.dirname(os.path.abspath(__file__))
HITS = os.path.join(HERE, "hits")
TEMPLATES = os.path.join(HERE, "templates")
LOG = os.path.join(HERE, "rainbow_ping.log")
u, g = ctypes.windll.user32, ctypes.windll.gdi32
u.SetProcessDPIAware()


class BIH(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class FLASHWINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("hwnd", wt.HWND), ("dwFlags", wt.DWORD),
                ("uCount", wt.UINT), ("dwTimeout", wt.DWORD)]


def find_window():
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(h, _):
        # InternalGetWindowText reads the title without sending the window a message:
        # GetWindowTextLength/GetWindowText wait for a reply, so one hung window (or this
        # helper's own busy window) froze the helper for good (Dec 11: stuck here 90+ s).
        if not u.IsWindowVisible(h):
            return True
        b = ctypes.create_unicode_buffer(512)
        u.InternalGetWindowText(h, b, 512)
        if WINDOW_TITLE in b.value:
            found.append(h)
        return True
    u.EnumWindows(cb, 0)
    try:                     # skip look-alikes (e.g. a browser tab on the game's wiki): the game window has a CROSVM child
        import event_collector as ec
        top, child = ec.find_windows()
        if top and child:
            return top
    except Exception:
        pass
    return found[0] if found else None


def capture(h):
    r = wt.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    w, ht = r.right - r.left, r.bottom - r.top
    if w < 50 or ht < 50:
        return None
    hdc = u.GetWindowDC(h)
    mdc = g.CreateCompatibleDC(hdc)
    bmp = g.CreateCompatibleBitmap(hdc, w, ht)
    g.SelectObject(mdc, bmp)
    try:
        if not u.PrintWindow(h, mdc, 2):  # PW_RENDERFULLCONTENT: works when covered
            return None
        bi = BIH(biSize=ctypes.sizeof(BIH), biWidth=w, biHeight=-ht, biPlanes=1, biBitCount=32)
        buf = ctypes.create_string_buffer(w * ht * 4)
        g.GetDIBits(mdc, bmp, 0, ht, buf, ctypes.byref(bi), 0)
        return Image.frombuffer("RGB", (w, ht), buf, "raw", "BGRX", 0, 1)
    finally:
        g.DeleteObject(bmp); g.DeleteDC(mdc); u.ReleaseDC(h, hdc)


def find_canvas(img):
    """Locate the game canvas by its mauve top bar. Returns (x0, y0, scale) or None."""
    if hasattr(img, "crop"):                  # only the top rows are searched: don't convert the whole frame
        img = img.crop((0, 0, img.width, min(250, img.height)))
    a = np.asarray(img).astype(np.int16)
    for y in range(0, min(250, a.shape[0])):
        row = a[y]
        m = (abs(row[:, 0] - 107) < 12) & (abs(row[:, 1] - 81) < 12) & (abs(row[:, 2] - 82) < 12)
        if m.sum() > 0.4 * a.shape[1]:
            xs = np.where(m)[0]
            return int(xs.min()), y, (xs.max() - xs.min() + 1) / REF_W
    return None


def map_box(cv, box, pad=0):
    x0, y0, s = cv
    return (round(x0 + (box[0] - pad - REF_X0) * s), round(y0 + (box[1] - pad - REF_Y0) * s),
            round(x0 + (box[2] + pad - REF_X0) * s), round(y0 + (box[3] + pad - REF_Y0) * s))


PAD = 3
BLUR = 1.0


def label_crop(img, cv, box):
    """Crop a label region (with padding) and normalise it to reference scale, greyscale."""
    w, h = box[2] - box[0] + 2 * PAD, box[3] - box[1] + 2 * PAD
    c = img.crop(map_box(cv, box, PAD)).convert("L").resize((w, h), Image.BILINEAR)
    # Slight blur so pixel-font text still matches after the game rescales it
    return np.asarray(c.filter(ImageFilter.GaussianBlur(BLUR))).astype(np.float32)


def similarity(crop, tmpl):
    """Best normalised correlation of tmpl (unpadded) anywhere inside the padded crop."""
    th, tw = tmpl.shape
    t = tmpl - tmpl.mean(); tn = np.sqrt((t * t).sum()) or 1
    best = -1.0
    for dy in range(crop.shape[0] - th + 1):
        for dx in range(crop.shape[1] - tw + 1):
            p = crop[dy:dy + th, dx:dx + tw]; p = p - p.mean()
            pn = np.sqrt((p * p).sum()) or 1
            best = max(best, float((p * t).sum() / (pn * tn)))
    return best


def load_templates():
    t = {}
    if os.path.isdir(TEMPLATES):
        for f in os.listdir(TEMPLATES):
            if f.endswith(".png"):
                t[f[:-4]] = np.asarray(Image.open(os.path.join(TEMPLATES, f)).convert("L")).astype(np.float32)
    return t


def read_toggle(img, cv, templates):
    """Returns (state, similarity): state is a mode name, 'unknown' (label visible but
    unrecognised) or 'hidden' (label not visible / covered)."""
    if "header" not in templates:
        return "hidden", 0.0
    if similarity(label_crop(img, cv, HEADER), templates["header"]) < MATCH_MIN:
        return "hidden", 0.0
    line = label_crop(img, cv, LINE)
    scores = {m: similarity(line, templates[m]) for m in MODES if m in templates}
    if not scores:
        return "unknown", 0.0
    best = max(scores, key=scores.get)
    return (best if scores[best] >= MATCH_MIN else "unknown"), round(scores[best], 3)


def learn(img, name):
    cv = find_canvas(img)
    if not cv:
        sys.exit("Couldn't find the game canvas in the window.")
    os.makedirs(TEMPLATES, exist_ok=True)
    box = HEADER if name == "header" else LINE
    crop = label_crop(img, cv, box)[PAD:-PAD, PAD:-PAD]
    Image.fromarray(crop.clip(0, 255).astype(np.uint8)).save(os.path.join(TEMPLATES, name + ".png"))
    print(f"Saved template '{name}'.")


def score(img, cv):
    if cv:
        box = map_box(cv, FIELD)
    else:  # fallback: fractions of the 1274x789 window the field was first measured on
        W, H = img.size
        box = (int(W*150/1274), int(H*135/789), int(W*600/1274), int(H*505/789))
    a = np.asarray(img.crop(box).convert("HSV")).astype(np.int32)
    hh, s, v = a[..., 0], a[..., 1], a[..., 2]
    m = (s > 150) & (v > 140)
    frac = np.bincount(hh[m] * HUE_BINS // 256, minlength=HUE_BINS) / m.size
    # Ignore the dominant hue so whole-screen tints (e.g. green golden floors) don't count
    mass = 100 * (frac.sum() - frac.max())
    lit = int((frac > BIN_MIN_FRACTION).sum())
    return round(float(mass), 2), lit


def ping(h=None):
    if h:
        fw = FLASHWINFO(ctypes.sizeof(FLASHWINFO), h, 3 | 12, 0, 0)  # flash taskbar until focused
        u.FlashWindowEx(ctypes.byref(fw))
    for _ in range(REPEAT_PINGS):
        winsound.Beep(1319, 120); winsound.Beep(1760, 120); winsound.Beep(2637, 260)
        time.sleep(0.35)


def warn_sound(h=None):
    if h:
        fw = FLASHWINFO(ctypes.sizeof(FLASHWINFO), h, 3 | 12, 0, 0)
        u.FlashWindowEx(ctypes.byref(fw))
    for _ in range(2):
        winsound.Beep(523, 250); winsound.Beep(392, 250); winsound.Beep(262, 450)
        time.sleep(0.3)


def ask_mode():
    if "--mode" in sys.argv:
        m = sys.argv[sys.argv.index("--mode") + 1].lower()
        if m in MODES or m == "none":
            return None if m == "none" else m
        sys.exit(f"Unknown mode '{m}'. Use one of: {', '.join(MODES)}, none")
    keys = list(MODES)
    print("Which setting should the drone pause toggle be on?")
    for i, k in enumerate(keys, 1):
        print(f"  {i}) {MODES[k]}")
    print(f"  {len(keys) + 1}) Don't check the toggle")
    while True:
        a = input("Enter a number: ").strip()
        if a.isdigit() and 1 <= int(a) <= len(keys) + 1:
            return keys[int(a) - 1] if int(a) <= len(keys) else None


def log(msg):
    line = f"[{datetime.datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main():
    if "--test" in sys.argv:
        ping(); return
    if "--test-warning" in sys.argv:
        warn_sound(); return
    if "--learn" in sys.argv:
        h = find_window(); img = capture(h) if h else None
        if img is None:
            sys.exit("Game window not found or minimized.")
        learn(img, sys.argv[sys.argv.index("--learn") + 1]); return
    # Single-instance guard: a named mutex Windows releases automatically when this process exits
    k = ctypes.windll.kernel32
    k.CreateMutexW.restype = wt.HANDLE
    global _mutex
    _mutex = k.CreateMutexW(None, False, "Local\\RainbowPingIdleObeliskMiner")
    if k.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        print("Rainbow Ping is already running in another window - closing this one.")
        time.sleep(4); return
    verbose = "--verbose" in sys.argv
    os.makedirs(HITS, exist_ok=True)
    templates = load_templates()
    intended = ask_mode()
    if intended and intended not in templates:
        print(f"No saved label image for '{MODES[intended]}' - toggle check disabled.")
        intended = None
    streak, last_alert, last_status, missing_logged = 0, 0.0, 0.0, False
    wrong, last_warn, warned, hidden_since, hidden_logged = 0, 0.0, False, None, False
    log("Rainbow Ping running. Leave the game window open (covered is fine, minimized is not). Ctrl+C to stop.")
    log(f"Toggle check: expecting 'Drones Paused on {MODES[intended]}'." if intended else "Toggle check: off.")
    while True:
        h = find_window()
        img = capture(h) if h else None
        if img is None or (h and u.IsIconic(h)):
            if not missing_logged:
                log("Game window not found or minimized - waiting...")
                missing_logged = True
            time.sleep(3); continue
        missing_logged = False
        cv = find_canvas(img)
        mass, lit = score(img, cv)
        hit = mass >= MASS_MIN and lit >= LIT_MIN
        streak = streak + 1 if hit else 0
        now = time.time()
        state, sim = read_toggle(img, cv, templates) if (intended and cv) else ("off", 0)
        if verbose:
            print(f"mass={mass} lit={lit}{' HIT' if hit else ''} toggle={state} ({sim})", flush=True)
        if intended:
            if state in ("hidden", "off"):
                hidden_since = hidden_since or now
                if now - hidden_since > 60 and not hidden_logged:
                    log("Can't see the drone pause toggle (panel closed or covered) - not checking it until it's visible.")
                    hidden_logged = True
            else:
                if hidden_logged:
                    log("Drone pause toggle visible again.")
                hidden_since, hidden_logged = None, False
                if state == intended:
                    if warned:
                        log(f"Toggle fixed: 'Drones Paused on {MODES[intended]}'.")
                        winsound.Beep(1047, 150)
                    wrong, warned = 0, False
                else:
                    wrong += 1
                    if wrong >= WRONG_CONFIRM and now - last_warn > WRONG_REPEAT:
                        last_warn, warned = now, True
                        shown = MODES.get(state, "an unrecognised setting")
                        log(f"WRONG TOGGLE: drones pause on '{shown}', you wanted '{MODES[intended]}'.")
                        warn_sound(h)
        if streak >= CONFIRM and now - last_alert > COOLDOWN:
            last_alert = now
            path = os.path.join(HITS, f"hit_{datetime.datetime.now():%Y%m%d_%H%M%S}_m{mass}.png")
            img.save(path)
            log(f"RAINBOW! color mass {mass}%, {lit} hue bands - screenshot {path}")
            ping(h)
        elif now - last_status > 300:
            last_status = now
            log(f"watching... color mass {mass}%, {lit} hue bands")
        time.sleep(CHECK_EVERY)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
