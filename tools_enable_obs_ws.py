"""One-off (Dec 17): switch on OBS's WebSocket server so the helper can ask OBS to save replays.
Stops OBS first (so it can't write its old settings back), flips server_enabled, keeps the password,
and clears OBS's crash marker. The helper starts OBS again on its next start."""
import json, os, subprocess, time, shutil

cfg = os.path.join(os.environ["APPDATA"], "obs-studio", "plugin_config", "obs-websocket", "config.json")
subprocess.run(["taskkill", "/F", "/IM", "obs64.exe"], capture_output=True)
time.sleep(2)
shutil.copy(cfg, cfg + ".backup_before_helper")
with open(cfg, encoding="utf-8") as f:
    c = json.load(f)
c["server_enabled"] = True
c["auth_required"] = True
c["alerts_enabled"] = False
with open(cfg, "w", encoding="utf-8") as f:
    json.dump(c, f, indent=2)
sentinel = os.path.join(os.environ["APPDATA"], "obs-studio", ".sentinel")
if os.path.isdir(sentinel):
    for n in os.listdir(sentinel):
        os.remove(os.path.join(sentinel, n))
with open(cfg, encoding="utf-8") as f:
    c2 = json.load(f)
print("server_enabled =", c2["server_enabled"], "| auth_required =", c2["auth_required"],
      "| password kept:", bool(c2.get("server_password")))
