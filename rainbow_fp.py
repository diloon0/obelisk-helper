"""Rainbow-floor fingerprint: the rainbow stars a rainbow (or golden rainbow) floor lays over the mine
are drawn in the same place on every biome. POINTS are pixels in the middle of those stars, in the
helper's reference coordinates (Layout), with their colour (B, G, R). A rainbow floor matches nearly
all of them (0.8-1.0); every other floor matches almost none (under 0.1) - measured on ~7,000
recorded frames and ~1,000 saved rainbow pictures. The overlay appears and vanishes within one frame.

The mine picture can sit a little higher or lower (seen in some saved pictures, ~20-30 px), so
score() tries small shifts and keeps the best; the last good shift is tried first."""
import numpy as np

TOL = 30            # per-channel colour tolerance
SHIFTS = [(dx, dy) for dy in range(-36, 13, 2) for dx in (-2, 0, 2)]   # capture px

POINTS = [
    (270.1, 433.1, (16, 138, 222)),
    (242.9, 424.9, (33, 178, 231)),
    (764.1, 597.1, (74, 55, 198)),
    (281.0, 403.9, (57, 40, 181)),
    (738.9, 608.0, (41, 125, 240)),
    (522.5, 610.0, (41, 153, 231)),
    (437.5, 372.6, (74, 56, 206)),
    (545.0, 625.7, (41, 154, 231)),
    (366.7, 359.6, (33, 130, 231)),
    (762.7, 637.2, (41, 154, 231)),
    (319.1, 303.8, (8, 40, 206)),
    (240.9, 282.1, (16, 134, 231)),
    (742.3, 676.7, (156, 150, 57)),
    (541.6, 669.9, (115, 195, 66)),
    (589.9, 663.1, (23, 137, 231)),
    (259.2, 261.7, (13, 56, 217)),
    (694.0, 657.0, (189, 134, 57)),
    (285.8, 281.4, (8, 34, 205)),
    (513.7, 652.2, (115, 195, 66)),
    (560.0, 649.5, (33, 178, 231)),
    (266.1, 301.8, (17, 134, 225)),
    (717.1, 642.0, (16, 182, 90)),
    (790.6, 639.3, (33, 85, 222)),
    (490.6, 635.2, (90, 170, 41)),
    (355.2, 331.7, (33, 60, 231)),
    (317.1, 331.7, (16, 134, 226)),
    (239.5, 332.4, (156, 154, 57)),
    (289.2, 333.8, (8, 190, 189)),
    (395.3, 350.8, (33, 60, 230)),
    (338.9, 353.5, (16, 134, 224)),
    (246.3, 365.1, (189, 73, 123)),
    (308.9, 367.1, (99, 174, 41)),
    (404.2, 378.0, (42, 131, 240)),
    (700.1, 617.5, (8, 190, 181)),
    (236.1, 390.9, (20, 81, 235)),
    (424.6, 397.1, (33, 125, 231)),
    (456.6, 607.3, (96, 173, 41)),
    (420.5, 607.3, (189, 132, 61)),
    (495.3, 605.9, (33, 178, 231)),
    (717.8, 588.2, (8, 65, 222)),
    (730.7, 561.7, (57, 40, 181)),
    (360.6, 554.9, (156, 150, 57)),
    (636.8, 550.1, (16, 134, 231)),
    (626.6, 514.8, (8, 40, 206)),
    (318.4, 527.0, (156, 151, 60)),
    (496.7, 514.1, (189, 130, 57)),
    (278.3, 505.2, (189, 134, 57)),
    (305.5, 502.5, (90, 174, 41)),
    (442.3, 420.9, (16, 130, 222)),
    (543.6, 493.7, (16, 130, 222)),
    (476.3, 490.9, (181, 170, 82)),
    (334.1, 422.9, (188, 69, 122)),
    (317.8, 478.0, (8, 150, 214)),
    (268.1, 473.3, (90, 174, 41)),
    (498.1, 473.3, (33, 178, 231)),
    (439.5, 469.9, (169, 160, 70)),
    (293.3, 460.3, (8, 154, 222)),
    (472.9, 456.2, (8, 154, 222)),
    (361.3, 425.6, (189, 130, 57)),
    (413.7, 427.7, (33, 211, 206)),
    (310.3, 436.5, (8, 40, 205)),
    (498.7, 433.1, (33, 74, 231)),
    (545.7, 466.5, (8, 65, 222)),
    (591.9, 511.4, (16, 105, 231)),
    (566.8, 528.4, (8, 186, 181)),
    (589.2, 545.4, (8, 186, 181)),
    (463.4, 579.4, (33, 178, 231)),
    (695.4, 572.6, (8, 69, 222)),
    (666.8, 560.3, (16, 101, 231)),
    (415.1, 569.9, (16, 182, 90)),
    (638.9, 582.1, (8, 190, 181)),
    (367.4, 527.0, (8, 192, 184)),
    (609.0, 633.1, (57, 36, 181)),
    (555.2, 554.2, (189, 133, 57)),
    (645.7, 676.7, (8, 69, 222)),
    (580.4, 628.4, (8, 69, 222)),
    (681.8, 597.1, (8, 154, 224)),
]
_REF = np.array([(x, y) for x, y, _ in POINTS], float)
_COL = np.array([c for _, _, c in POINTS], np.int16)
_last = [(0, 0)]


def score(img, L):
    """Fraction of the fingerprint pixels showing their rainbow-star colour (best small shift)."""
    h, w = img.shape[:2]
    pts = np.array([L.pt(x, y) for x, y in _REF], int)
    def at(dx, dy):
        xs = np.clip(pts[:, 0] + dx, 0, w - 1); ys = np.clip(pts[:, 1] + dy, 0, h - 1)
        return float((np.abs(img[ys, xs].astype(np.int16) - _COL).max(-1) <= TOL).mean())
    best = at(*_last[0])
    if best >= 0.8:
        return best
    for d in SHIFTS:                     # look around for the best shift
        v = at(*d)
        if v > best:
            best, bd = v, d
            if best >= 0.6:
                _last[0] = bd
    return best

# Where the mine's rocks stand (ten of the twelve: the two lowest hide behind the bomb menu).
ROCKS = [(361, 280), (434, 320), (507, 360), (582, 398), (656, 439),
         (359, 477), (434, 514), (507, 556), (581, 593), (657, 634)]


def rocks(img, L):
    """'mined' (at least 7 of the 10 rocks dark), 'fresh' (at least 7 bright) or None. A mined rock's
    middle reads ~28 of 255 (it stays dark until the next floor), a standing one ~125."""
    h, w = img.shape[:2]
    d = max(2, int(round(10.9 * L.s)))
    v = []
    for x, y in ROCKS:
        px, py = L.pt(x, y)
        p = img[max(0, py - d):min(h, py + d), max(0, px - d):min(w, px + d)]
        if p.size == 0:
            return None
        v.append(float(p.max(-1).mean()))
    if sum(a < 55 for a in v) >= 7:
        return "mined"
    if sum(a > 80 for a in v) >= 7:
        return "fresh"
    return None
