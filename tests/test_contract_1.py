"""Contracts right after a prestige, at the laptop's window size: "Contract 1", floor 1. The word's last letter and the arrow's
tip used to end up in the numbers' boxes (Dec 28), so neither could be read.   python tests/test_contract_1.py"""
import os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import cv2      # noqa: E402
import numpy as np      # noqa: E402
import event_collector as ec, readers      # noqa: E402

im = np.zeros((1540, 2472, 3), np.uint8)
part = cv2.imread(os.path.join(HERE, "tests", "contract_1.png"))
im[190:190 + part.shape[0], 1350:1350 + part.shape[1]] = part
L = ec.Layout((156, 45, 1.4698162729658792))
got = [readers.field(im, L, k) for k in ("contract", "contract_floor", "points")]
assert got == [1, 1, 0], got
assert readers.progress(im, L) == (473185, 10) and readers.auto_complete(im, L) is False and readers.contract_full(im, L)
print("contract 1: all right")
