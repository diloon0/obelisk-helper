"""Set up OBS on another computer the way the laptop has it (Dec 21 2026, for the home desktop).

Adds a separate OBS profile and scene collection, both called "Obelisk", next to whatever OBS already
has, so old settings (streaming etc.) are left alone. Copied from the laptop (templates in obs/):
  - the scene: one window capture of the game window ("Idle Obelisk Miner - ..."), cursor shown;
  - the profile: Simple output mode, 30 fps, half-size video, replay buffer of the last 30 s saved
    as "Replay <date time>.mp4" in Videos\\Obelisk replays, and F9 = "save replay".
Fitted to this computer: the canvas matches the game window's size (if the game is open), the video
encoder matches the graphics card, and the folder is this account's Videos folder.

Run it with OBS closed, from a real terminal - not from inside the Claude app, whose writes to
%APPDATA% only the app itself would see:
    python tools_setup_obs.py            (add --appdata <folder> to try it on a scratch copy)
Afterwards: start OBS, choose Profile > Obelisk and Scene Collection > Obelisk, click the game in the
Sources list and press Ctrl+F (fit to screen). Then run tools_enable_obs_ws.py so the helper can talk
to OBS (it keeps OBS's own password; nothing is typed or stored by the helper).
"""
import ctypes, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
GAME_TITLE = "Idle Obelisk Miner"


def appdata():
    if "--appdata" in sys.argv:
        return sys.argv[sys.argv.index("--appdata") + 1]
    return os.environ["APPDATA"]


def obs_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq obs64.exe", "/NH"], capture_output=True, text=True,
                         creationflags=0x08000000).stdout
    return "obs64.exe" in out.lower()


def videos_folder():
    """This account's Videos folder (it may have been moved, e.g. to OneDrive)."""
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x000E, None, 0, buf) == 0 and buf.value:   # CSIDL_MYVIDEO
        return buf.value
    return os.path.join(os.path.expanduser("~"), "Videos")


def encoder():
    """OBS Simple-mode encoder for this graphics card: NVIDIA nvenc, AMD amd, Intel qsv, else x264."""
    try:
        names = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "(Get-CimInstance Win32_VideoController).Name"],
                               capture_output=True, text=True, creationflags=0x08000000).stdout
    except Exception:
        names = ""
    low = names.lower()
    for key, enc in (("nvidia", "nvenc"), ("amd", "amd"), ("radeon", "amd"), ("intel", "qsv")):
        if key in low:
            return enc, names.strip().replace("\n", ", ")
    return "x264", names.strip().replace("\n", ", ") or "unknown"


def game_size():
    """The game window's inside size in real pixels, or None if it isn't open."""
    u = ctypes.windll.user32
    try:
        u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))    # per-monitor aware: real pixels
    except Exception:
        pass
    found = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(h, _):
        n = u.GetWindowTextLengthW(h)
        if n:
            b = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, b, n + 1)
            if b.value.startswith(GAME_TITLE) and u.IsWindowVisible(h):
                found.append(h)
        return True
    u.EnumWindows(proto(cb), 0)
    if not found:
        return None
    r = (ctypes.c_long * 4)()
    u.GetClientRect(ctypes.c_void_p(found[0]), r)
    w, h = r[2] - r[0], r[3] - r[1]
    return (w, h) if w > 100 and h > 100 else None


def main():
    if obs_running() and "--appdata" not in sys.argv:
        sys.exit("OBS is running: close it first (also from the tray, next to the clock), then run this again.")
    root = os.path.join(appdata(), "obs-studio", "basic")
    prof_dir = os.path.join(root, "profiles", "Obelisk")
    scene_file = os.path.join(root, "scenes", "Obelisk.json")
    for p in (prof_dir, scene_file):
        if os.path.exists(p):
            # outside profiles/ and scenes/, so OBS's menus don't list the old copy too
            bdir = os.path.join(os.path.dirname(root), "backup_before_obelisk_setup")
            os.makedirs(bdir, exist_ok=True)
            dest, n = os.path.join(bdir, os.path.basename(p)), 1
            while os.path.exists(dest):
                n += 1
                dest = os.path.join(bdir, f"{n}_" + os.path.basename(p))
            shutil.move(p, dest)
            print("  kept the old one as", dest)
    os.makedirs(prof_dir)
    os.makedirs(os.path.dirname(scene_file), exist_ok=True)

    ini = open(os.path.join(HERE, "obs", "basic.ini"), encoding="utf-8").read()
    replays = os.path.join(videos_folder(), "Obelisk replays")
    os.makedirs(replays, exist_ok=True)
    ini = ini.replace("FilePath=VIDEOS/Obelisk replays", "FilePath=" + replays.replace("\\", "/"))
    enc, gpu = encoder()
    ini = re.sub(r"(?m)^RecEncoder=.*$", "RecEncoder=" + enc, ini)
    size = game_size()
    if size:
        w, h = size
        ow, oh = (w // 2) & ~1, (h // 2) & ~1
        for k, v in (("BaseCX", w), ("BaseCY", h), ("OutputCX", ow), ("OutputCY", oh)):
            ini = re.sub(rf"(?m)^{k}=.*$", f"{k}={v}", ini)
    # OBS reads profiles as UTF-8 with a byte-order mark, like the ones it writes itself
    open(os.path.join(prof_dir, "basic.ini"), "w", encoding="utf-8-sig").write(ini)
    with open(os.path.join(prof_dir, "streamEncoder.json"), "w", encoding="utf-8") as f:
        f.write("{}")
    shutil.copy(os.path.join(HERE, "obs", "Obelisk.json"), scene_file)

    print("  profile:", prof_dir)
    print("  scene collection:", scene_file)
    print("  replays go to:", replays)
    print(f"  encoder: {enc} (graphics: {gpu})")
    print(f"  canvas: {size[0]}x{size[1]}, video {ow}x{oh}" if size else
          "  canvas: the laptop's 2468x1536 (the game isn't open) - set it in Settings > Video, or rerun with the game open")
    print("Next: start OBS, pick Profile > Obelisk and Scene Collection > Obelisk, select the game source and press "
          "Ctrl+F. Then close OBS and run tools_enable_obs_ws.py.")


if __name__ == "__main__":
    main()
