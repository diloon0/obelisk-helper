"""Which zone the mine is in, by its background. So far only the Deep-Sea zone (dark blue stone with
purple shells) is known: POINTS are steady background pixels of it, in the helper's reference
coordinates (Layout), with their colour (B, G, R). Rocks, buttons, the bomb menu and damage numbers were
left out when they were picked."""
import numpy as np

TOL = 30            # per-channel colour tolerance
SEEN = 0.6          # share of the points that must match

POINTS = [
    (370, 175, (204, 139, 208)),
    (586, 175, (114, 64, 55)),
    (247, 181, (154, 69, 91)),
    (646, 187, (114, 64, 55)),
    (172, 199, (87, 114, 162)),
    (709, 223, (123, 60, 56)),
    (796, 223, (112, 63, 57)),
    (535, 247, (123, 60, 56)),
    (661, 265, (91, 46, 49)),
    (238, 268, (151, 67, 86)),
    (478, 268, (121, 60, 56)),
    (310, 283, (123, 60, 56)),
    (583, 286, (123, 60, 56)),
    (751, 292, (125, 51, 65)),
    (811, 295, (114, 64, 55)),
    (373, 319, (114, 64, 55)),
    (472, 331, (100, 54, 49)),
    (538, 331, (113, 64, 56)),
    (655, 337, (123, 50, 67)),
    (172, 340, (144, 91, 130)),
    (754, 352, (114, 63, 57)),
    (268, 373, (112, 64, 55)),
    (355, 382, (114, 64, 55)),
    (463, 394, (114, 64, 55)),
    (616, 394, (114, 64, 55)),
    (739, 421, (123, 59, 58)),
    (844, 430, (114, 63, 57)),
    (568, 442, (114, 64, 55)),
    (304, 454, (114, 64, 55)),
    (391, 469, (123, 60, 56)),
    (787, 469, (99, 54, 48)),
    (643, 478, (89, 47, 49)),
    (841, 496, (123, 60, 56)),
    (730, 499, (125, 59, 55)),
    (580, 505, (123, 59, 57)),
    (253, 511, (114, 64, 55)),
    (322, 514, (93, 49, 47)),
    (385, 529, (123, 60, 56)),
    (784, 529, (121, 58, 54)),
    (673, 535, (114, 64, 55)),
    (172, 550, (123, 60, 56)),
    (436, 565, (123, 60, 55)),
    (325, 577, (114, 64, 55)),
    (259, 583, (123, 60, 56)),
    (619, 589, (114, 64, 55)),
    (706, 589, (112, 65, 57)),
    (769, 592, (140, 88, 123)),
    (511, 613, (123, 51, 65)),
    (175, 640, (114, 64, 55)),
    (730, 652, (112, 63, 57)),
    (265, 658, (123, 60, 56)),
    (811, 667, (130, 68, 79)),
    (598, 670, (123, 51, 65)),
    (658, 682, (123, 59, 58)),
    (532, 688, (123, 51, 65)),
    (349, 709, (114, 64, 55)),
    (223, 727, (123, 60, 56)),
    (736, 736, (115, 65, 56)),
    (595, 748, (123, 60, 56)),
    (175, 772, (114, 63, 57)),
    (709, 802, (123, 60, 56)),
    (229, 805, (123, 60, 56)),
    (775, 823, (114, 64, 55)),
    (175, 841, (114, 64, 55)),
    (700, 868, (114, 63, 57)),
    (250, 880, (89, 47, 49)),
    (187, 910, (123, 60, 56)),
    (823, 916, (175, 64, 88)),
    (211, 970, (91, 47, 47)),
    (739, 970, (172, 33, 114)),
]
_REF = np.array([(x, y) for x, y, _ in POINTS], float)
_COL = np.array([c for _, _, c in POINTS], np.float32)


def _pixels(img, L):
    h, w = img.shape[:2]
    p = np.array([L.pt(x, y) for x, y in _REF], int)
    return img[np.clip(p[:, 1], 0, h - 1), np.clip(p[:, 0], 0, w - 1)].astype(np.float32)


def score(img, L):
    """Share of the points showing Deep-Sea's colours."""
    return float((np.abs(_pixels(img, L) - _COL).max(-1) <= TOL).mean())


def deep_sea(img, L):
    """True: the mine shows the Deep-Sea zone. None: it shows it darkened (a popup is open), so this
    look says nothing. False: anything else."""
    px = _pixels(img, L)
    if (np.abs(px - _COL).max(-1) <= TOL).mean() >= SEEN:
        return True
    k = float(np.median(px.sum(-1) / _COL.sum(-1)))
    if 0.15 <= k < 0.95 and (np.abs(px - _COL * k).max(-1) <= max(6, TOL * k * 0.5)).mean() >= SEEN:
        return None
    return False
