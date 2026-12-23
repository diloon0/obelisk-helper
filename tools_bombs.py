"""Makes readers_bombs.npz (each bomb's fingerprint) from pictures named home@bomb_<key>.png, each taken
with that bomb selected. Developer tool: python tools_bombs.py <picture folder>."""
import os, sys
import numpy as np
import cv2
sys.argv, ARGS = [sys.argv[0], "--no-lock"], sys.argv[1:]
import event_collector as ec      # noqa: E402
import readers      # noqa: E402

N = 48                         # points per bomb
out = {}
for key in readers.BOMB_SLOTS:
    im = cv2.imread(os.path.join(ARGS[0], f"home@bomb_{key}.png"))
    L = ec.Layout(ec._find_mauve(im))
    cx, cy = L.pt(*readers.BOMB_SHOWN)
    r = int(17 * L.s)
    p = im[cy - r:cy + r, cx - r:cx + r]
    k = np.ones((3, 3), np.uint8)
    flat = (cv2.dilate(p, k).astype(int) - cv2.erode(p, k)).max(2) <= 24        # inside one drawn pixel
    back = np.abs(p.astype(int) - np.median(p[:4].reshape(-1, 3), 0)).max(2) < 14
    ys, xs = np.nonzero(flat & ~back)
    pts = np.stack([xs, ys], 1)
    take = [0]                                                                   # spread over the drawing
    d = np.full(len(pts), 1e9)
    while len(take) < min(N, len(pts)):
        d = np.minimum(d, np.hypot(*(pts - pts[take[-1]]).T))
        take.append(int(d.argmax()))
    q = pts[take]
    out[key + "_at"] = ((q - r) / L.s).astype(np.float32)
    out[key + "_col"] = p[q[:, 1], q[:, 0]].astype(np.int16)
np.savez_compressed(readers.BOMB_FILE, **out)
print({k[:-3]: len(v) for k, v in out.items() if k.endswith("_at")})
