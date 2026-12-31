"""The Windows clipboard: remember what's on it, read its text, and put back what was there. Used by statexport.py: the
game can only hand its stats over through the clipboard, and what you had copied yourself mustn't get lost by that.
What's remembered stays in memory; it's never written to a file or the log."""
import ctypes
import time
from ctypes import wintypes as wt

u, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
for f, res, args in ((u.OpenClipboard, wt.BOOL, [wt.HWND]), (u.CloseClipboard, wt.BOOL, []), (u.EmptyClipboard, wt.BOOL, []),
                     (u.EnumClipboardFormats, wt.UINT, [wt.UINT]), (u.GetClipboardData, wt.HANDLE, [wt.UINT]),
                     (u.SetClipboardData, wt.HANDLE, [wt.UINT, wt.HANDLE]), (u.GetClipboardSequenceNumber, wt.DWORD, []),
                     (u.GetClipboardFormatNameW, ctypes.c_int, [wt.UINT, wt.LPWSTR, ctypes.c_int]),
                     (u.RegisterClipboardFormatW, wt.UINT, [wt.LPCWSTR]),
                     (u.CreateWindowExW, wt.HWND, [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, *[ctypes.c_int] * 4, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]),
                     (u.DestroyWindow, wt.BOOL, [wt.HWND]),
                     (k.GlobalAlloc, wt.HGLOBAL, [wt.UINT, ctypes.c_size_t]), (k.GlobalFree, wt.HGLOBAL, [wt.HGLOBAL]),
                     (k.GlobalLock, wt.LPVOID, [wt.HGLOBAL]), (k.GlobalUnlock, wt.BOOL, [wt.HGLOBAL]), (k.GlobalSize, ctypes.c_size_t, [wt.HGLOBAL])):
    f.restype, f.argtypes = res, args

TEXT = 13                                  # CF_UNICODETEXT
DRAWINGS = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E, *range(0x200, 0x400)}      # not plain memory; Windows makes a picture's again from its DIB
OLE = {"DataObject", "Ole Private Data"}   # only mean something to the program that copied
QUIET = "ExcludeClipboardContentFromMonitorProcessing"      # keeps what's put back from showing up twice in Win+V


class _Open:
    """The clipboard, opened. Raises OSError if another program keeps it."""

    def __enter__(self):
        self.w = u.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, wt.HWND(-3), None, None, None)      # an owner that's never seen
        for _ in range(25):
            if u.OpenClipboard(self.w):
                return self
            time.sleep(0.02)
        self.gone()
        raise OSError("the clipboard is in use")

    def __exit__(self, *_):
        u.CloseClipboard()
        self.gone()

    def gone(self):                        # (at once: a window that doesn't answer would hold up the next program that copies)
        if self.w:
            u.DestroyWindow(self.w)


def _bytes(fmt):
    h = u.GetClipboardData(fmt)
    p = k.GlobalLock(h) if h else None
    if not p:
        return None
    try:
        return ctypes.string_at(p, k.GlobalSize(h))
    finally:
        k.GlobalUnlock(h)


def _text():
    b = _bytes(TEXT)
    return None if b is None else b[:len(b) // 2 * 2].decode("utf-16-le", "replace").split("\0")[0]


def _name(fmt):
    b = ctypes.create_unicode_buffer(128)
    return b.value if u.GetClipboardFormatNameW(fmt, b, 128) else ""


def number():
    """Goes up whenever something is copied, by any program."""
    return u.GetClipboardSequenceNumber()


def text():
    """The text on the clipboard, or None."""
    try:
        with _Open():
            return _text()
    except OSError:
        return None


def take():
    """What's on the clipboard, in every form it can be pasted as -> [(form, bytes)], empty if nothing is.
    None if it can't be remembered (in use, or nothing but a drawing): then it's better left alone."""
    out, seen, fmt = [], 0, 0
    try:
        with _Open():
            while fmt := u.EnumClipboardFormats(fmt):
                seen += 1
                if fmt in DRAWINGS or fmt >= 0xC000 and _name(fmt) in OLE:
                    continue
                b = _bytes(fmt)
                if b:
                    out.append((fmt, b))
    except OSError:
        return None
    return out if out or not seen else None


def give(what, instead_of):
    """Put `what` (from take) back - only if the clipboard still holds the text `instead_of`. -> did it?"""
    try:
        with _Open():
            if _text() != instead_of or not u.EmptyClipboard():
                return False
            quiet = u.RegisterClipboardFormatW(QUIET)
            for fmt, b in what + ([(quiet, b"\1\0\0\0")] if what and quiet not in dict(what) else []):
                h = k.GlobalAlloc(2, len(b))
                p = k.GlobalLock(h) if h else None
                if not p:
                    continue
                ctypes.memmove(p, b, len(b))
                k.GlobalUnlock(h)
                if not u.SetClipboardData(fmt, h):
                    k.GlobalFree(h)
            return True
    except OSError:
        return False
