"""The gem count, read from saved pictures at every window size used so far (this computer only: hits/).
Touches neither the game nor data/.   python tests/test_gems.py [hits folder]"""
import os, sys, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HITS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "hits")
sys.argv = [sys.argv[0], "--no-lock"]
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import event_collector as ec, hud      # noqa: E402

KNOWN = {
    "lootbug_20261221_205859.png": 1837,
    "lootbug_20261221_215925.png": 1961,
    "lootbug_20261221_230511.png": 2119,
    "lootbug_20261221_235704.png": 2491,
    "lootbug_20261222_004636.png": 2652,
    "lootbug_20261222_014556.png": 2803,
    "lootbug_20261222_073857.png": 3692,
    "lootbug_20261222_075239.png": 3695,
    "store_fail_20261222_075702.png": 3680,
    "lootbug_20261222_165105.png": 4087,
    "bomber_20261222_171309.png": 4173,
    "lootbug_20261221_191443.png": 1271,
    "lootbug_20261222_170513.png": 4105,
    "lootbug_20261223_163827.png": 6075,
    "starfarm_20261222_161827.png": 3923,
    "lootbug_20261221_185635.png": 1286,
    "lootbug_20261221_190829.png": 1271,
    "freebie_before_20261222_084744.png": 3919,
    "lootbug_20261222_083626.png": 3875,
    "lootbug_20261222_095230.png": 4299,
    "lootbug_20261222_121516.png": 4694,
    "lootbug_20261222_195336.png": 4606,
}
D, bad, sizes, digits, t = hud.Digits(), [], set(), set(), 0.0
for name, want in KNOWN.items():
    im = cv2.imread(os.path.join(HITS, name))
    if im is None:
        bad.append((name, "missing")); continue
    L = ec.Layout(ec._find_mauve(im))
    a = time.perf_counter()
    got = hud.read_gems(im, L, D)
    t += time.perf_counter() - a
    sizes.add(im.shape[1]); digits |= set(str(want))
    if got != want:
        bad.append((name, got, want))
    dark = im // 4                                    # dimmed behind a popup: unreadable is fine, wrong is not
    if hud.read_gems(dark, L, D) not in (None, want):
        bad.append((name, "dimmed", hud.read_gems(dark, L, D)))
assert digits == set("0123456789") and len(sizes) >= 4, (digits, sizes)
print(f"gems: {len(KNOWN)} pictures, {len(sizes)} window sizes, {1000 * t / len(KNOWN):.1f} ms each", "all right" if not bad else "")
for b in bad:
    print("WRONG", b)
sys.exit(bool(bad))
