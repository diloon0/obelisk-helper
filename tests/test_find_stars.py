"""Finding shooting stars in one picture (stars.find_stars), with drawn stars. Capricorn's symbol is slate grey and so big that
it cuts the star's yellow into separate arms: most of its stars were overlooked until Dec 28.
Run: python tests/test_find_stars.py"""
import math
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stars                                                              # noqa: E402

LEMON, SLATE, DARK, RED, SAND = [tuple(int(c) for c in cv2.cvtColor(np.uint8([[p]]), cv2.COLOR_HSV2BGR)[0, 0]) for p in
                                 ((28, 119, 247), (106, 54, 156), (114, 72, 57), (178, 200, 130), (13, 72, 206))]


class L:
    s = 1.4993

    @staticmethod
    def box(b):
        return 0, 0, 600, 600


def star(img, x, y, turn, fill):
    pts = [(x + r * math.cos(turn + i * math.pi / 5), y + r * math.sin(turn + i * math.pi / 5)) for i in range(10)
           for r in [44 if i % 2 == 0 else 24]]
    cv2.fillPoly(img, [np.int32(pts)], LEMON)
    if fill is SLATE:                                                     # reaches right across the star
        a = turn + math.pi / 10
        d = np.array([math.cos(a), math.sin(a)]) * 30
        cv2.line(img, tuple(np.int32((x, y) - d).tolist()), tuple(np.int32((x, y) + d).tolist()), DARK, 26)
        cv2.line(img, tuple(np.int32((x, y) - d).tolist()), tuple(np.int32((x, y) + d).tolist()), SLATE, 18)
    elif fill:
        cv2.circle(img, (x, y), 12, fill, -1)


def field():
    return np.full((600, 600, 3), SAND, np.uint8)


for fill, name in ((SLATE, "Capricorn"), (RED, "a red symbol")):
    for q in range(12):                                                   # however far it has turned
        img = field()
        star(img, 200, 300, q * math.pi / 30, fill)
        star(img, 420, 180, q * math.pi / 25, fill)
        got = sorted(stars.find_stars(img, L))
        assert len(got) == 2 and math.hypot(got[0][0] - 200, got[0][1] - 300) < 14 and \
            math.hypot(got[1][0] - 420, got[1][1] - 180) < 14, (name, q, got)

img = field()                                                             # neither yellow nor grey alone is a star
star(img, 200, 300, 0, None)
cv2.rectangle(img, (350, 100), (430, 180), SLATE, -1)
cv2.rectangle(img, (400, 400), (520, 460), LEMON, -1)
assert stars.find_stars(img, L) == [], stars.find_stars(img, L)
print("find stars: all fine")
