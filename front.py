"""Bringing the game to the front for a few seconds, and then the window that was there before. Google Play Games only passes on
what the game copies while the game is the front window (Dec 31, from its own log). Only for when nobody is at the computer."""
import ctypes
import time
from ctypes import wintypes as wt

u = ctypes.WinDLL("user32")


class _Mouse(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("data", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("mouse", _Mouse)]


class _Last(ctypes.Structure):
    _fields_ = [("size", wt.UINT), ("time", wt.DWORD)]


for f, res, args in ((u.GetForegroundWindow, wt.HWND, []), (u.SetForegroundWindow, wt.BOOL, [wt.HWND]), (u.GetAncestor, wt.HWND, [wt.HWND, wt.UINT]),
                     (u.IsWindow, wt.BOOL, [wt.HWND]), (u.IsHungAppWindow, wt.BOOL, [wt.HWND]), (u.GetLastInputInfo, wt.BOOL, [ctypes.POINTER(_Last)]),
                     (u.SendInput, wt.UINT, [wt.UINT, ctypes.POINTER(_Input), ctypes.c_int])):
    f.restype, f.argtypes = res, args

own = None             # when the helper itself sent an input event, as Windows notes it: that wasn't you (ClickWatch.touching)
yours = 0              # and when you had used the mouse or keyboard before that


def last_input():
    """When the mouse or keyboard was last used (Windows' own clock, ms)."""
    li = _Last(ctypes.sizeof(_Last), 0)
    u.GetLastInputInfo(ctypes.byref(li))
    return li.time


def away():
    """Seconds since anybody used the mouse or keyboard (the helper's own events don't count)."""
    t = last_input()
    return ((ctypes.windll.kernel32.GetTickCount() - (yours if t == own else t)) & 0xFFFFFFFF) / 1000.0


def now():
    """The window in front, or None (the lock screen)."""
    h = u.GetForegroundWindow()
    return u.GetAncestor(h, 2) if h else None


def bring(h, wait=0.6):
    """Make `h` the front window. -> is it?"""
    if now() == h:
        return True
    if not h or not u.IsWindow(h) or u.IsHungAppWindow(h):
        return False
    global own, yours
    if last_input() != own:
        yours = last_input()
    nothing = _Input()                     # a mouse event without a movement or a click: Windows only lets the program with the
    u.SendInput(1, ctypes.byref(nothing), ctypes.sizeof(nothing))      # latest input choose the front window
    own = last_input()
    u.SetForegroundWindow(h)
    end = time.perf_counter() + wait
    while now() != h and time.perf_counter() < end:
        time.sleep(0.02)
    return now() == h
