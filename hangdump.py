"""Native (C-level) stacks of this process's threads, for the hang recorder.

Python's own stacks stop at the last Python line: a window frozen inside Tk or a Windows call
just shows "mainloop". This walks each thread's real stack with Windows' built-in dbghelp and
names each frame by module!nearest-export+offset (no symbol download needed) - enough to see
which Windows / Tcl call a thread is stuck in. Watch-only: it pauses each thread for a moment.

It always runs as a separate small program. Done from inside (until Dec 23 2026), pausing a thread that
held Python's lock locked up the whole helper for good: a short pause of the window became a freeze.
"""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
dbg = ctypes.WinDLL("dbghelp", use_last_error=True)

TH32CS_SNAPTHREAD = 0x4
THREAD_ALL = 0x0002 | 0x0008 | 0x0010 | 0x0040     # suspend/resume, get context, query info
CONTEXT_FULL = 0x10000B
IMAGE_FILE_MACHINE_AMD64 = 0x8664


class THREADENTRY32(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ThreadID", wt.DWORD),
                ("th32OwnerProcessID", wt.DWORD), ("tpBasePri", wt.LONG), ("tpDeltaPri", wt.LONG),
                ("dwFlags", wt.DWORD)]


class ADDRESS64(ctypes.Structure):
    _fields_ = [("Offset", ctypes.c_uint64), ("Segment", wt.WORD), ("Mode", ctypes.c_int)]


class KDHELP64(ctypes.Structure):
    _fields_ = [("data", ctypes.c_uint64 * 24)]


class STACKFRAME64(ctypes.Structure):
    _fields_ = [("AddrPC", ADDRESS64), ("AddrReturn", ADDRESS64), ("AddrFrame", ADDRESS64),
                ("AddrStack", ADDRESS64), ("AddrBStore", ADDRESS64), ("FuncTableEntry", ctypes.c_void_p),
                ("Params", ctypes.c_uint64 * 4), ("Far", wt.BOOL), ("Virtual", wt.BOOL),
                ("Reserved", ctypes.c_uint64 * 3), ("KdHelp", KDHELP64)]


class SYMBOL_INFOW(ctypes.Structure):
    _fields_ = [("SizeOfStruct", wt.ULONG), ("TypeIndex", wt.ULONG), ("Reserved", ctypes.c_uint64 * 2),
                ("Index", wt.ULONG), ("Size", wt.ULONG), ("ModBase", ctypes.c_uint64), ("Flags", wt.ULONG),
                ("Value", ctypes.c_uint64), ("Address", ctypes.c_uint64), ("Register", wt.ULONG),
                ("Scope", wt.ULONG), ("Tag", wt.ULONG), ("NameLen", wt.ULONG), ("MaxNameLen", wt.ULONG),
                ("Name", wt.WCHAR * 256)]


k32.OpenThread.restype = wt.HANDLE
k32.GetCurrentProcess.restype = wt.HANDLE
k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.K32GetModuleFileNameExW.argtypes = [wt.HANDLE, wt.HMODULE, wt.LPWSTR, wt.DWORD]
k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
dbg.SymFunctionTableAccess64.restype = ctypes.c_void_p
dbg.SymGetModuleBase64.restype = ctypes.c_uint64
dbg.SymFromAddrW.argtypes = [wt.HANDLE, ctypes.c_uint64, ctypes.POINTER(ctypes.c_uint64),
                             ctypes.POINTER(SYMBOL_INFOW)]
dbg.SymGetModuleBase64.argtypes = [wt.HANDLE, ctypes.c_uint64]
dbg.SymInitializeW.argtypes = [wt.HANDLE, wt.LPCWSTR, wt.BOOL]
dbg.SymRefreshModuleList.argtypes = [wt.HANDLE]
dbg.SymSetOptions.argtypes = [wt.DWORD]
dbg.SymFunctionTableAccess64.argtypes = [wt.HANDLE, ctypes.c_uint64]
k32.OpenThread.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.SuspendThread.argtypes = k32.ResumeThread.argtypes = [wt.HANDLE]
k32.SuspendThread.restype = k32.ResumeThread.restype = wt.DWORD
k32.GetThreadContext.argtypes = [wt.HANDLE, ctypes.c_void_p]
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.Thread32First.argtypes = k32.Thread32Next.argtypes = [wt.HANDLE, ctypes.c_void_p]
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
_SFTA = ctypes.cast(dbg.SymFunctionTableAccess64, ctypes.c_void_p)
_SGMB = ctypes.cast(dbg.SymGetModuleBase64, ctypes.c_void_p)
dbg.StackWalk64.argtypes = [wt.DWORD, wt.HANDLE, wt.HANDLE, ctypes.POINTER(STACKFRAME64), ctypes.c_void_p,
                            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]

_ready = False


def _init(proc):
    global _ready
    if not _ready:
        dbg.SymSetOptions(0x2 | 0x4 | 0x10)        # undecorate, deferred loads, load lines off
        dbg.SymInitializeW(proc, None, True)
        _ready = True
    else:
        dbg.SymRefreshModuleList(proc)


def _name(proc, addr):
    base = dbg.SymGetModuleBase64(proc, addr)
    mod = "?"
    if base:
        b = ctypes.create_unicode_buffer(260)
        k32.K32GetModuleFileNameExW(proc, wt.HMODULE(base), b, 260)
        mod = os.path.splitext(os.path.basename(b.value))[0] or hex(base)
    si = SYMBOL_INFOW(); si.SizeOfStruct = 88; si.MaxNameLen = 255           # sizeof(SYMBOL_INFOW) without the name
    disp = ctypes.c_uint64()
    if dbg.SymFromAddrW(proc, addr, ctypes.byref(disp), ctypes.byref(si)):
        return f"{mod}!{si.Name}+0x{disp.value:x}"
    return f"{mod}+0x{addr - base:x}" if base else hex(addr)


def _walk(proc, th, depth=40):
    ctx_buf = ctypes.create_string_buffer(1232 + 16)
    off = (-ctypes.addressof(ctx_buf)) % 16
    ctx = ctypes.addressof(ctx_buf) + off
    ctypes.c_uint32.from_address(ctx + 0x30).value = CONTEXT_FULL
    if not k32.GetThreadContext(th, ctypes.c_void_p(ctx)):
        return ["(couldn't read this thread's registers)"]
    rip = ctypes.c_uint64.from_address(ctx + 0xF8).value
    rsp = ctypes.c_uint64.from_address(ctx + 0x98).value
    rbp = ctypes.c_uint64.from_address(ctx + 0xA0).value
    sf = STACKFRAME64()
    sf.AddrPC.Offset, sf.AddrPC.Mode = rip, 3
    sf.AddrStack.Offset, sf.AddrStack.Mode = rsp, 3
    sf.AddrFrame.Offset, sf.AddrFrame.Mode = rbp, 3
    out = []
    for _ in range(depth):
        if not dbg.StackWalk64(IMAGE_FILE_MACHINE_AMD64, proc, th, ctypes.byref(sf), ctypes.c_void_p(ctx),
                               None, _SFTA, _SGMB, None):
            break
        if not sf.AddrPC.Offset:
            break
        out.append(_name(proc, sf.AddrPC.Offset))
    return out


def native_stacks(names=None):
    """-> text: every thread of this process with its native frames, taken by a separate program."""
    r = subprocess.run([sys.executable, os.path.abspath(__file__), str(os.getpid())], capture_output=True, text=True,
                       timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    out = r.stdout or f"(no native stacks: {r.stderr[-300:]})"
    for tid, name in (names or {}).items():
        out = out.replace(f"--- native thread {tid} ", f"--- native thread {tid} {name}")
    return out


def stacks_of(pid):
    """The same for another process."""
    if pid == os.getpid():
        raise ValueError("never from inside: see the top of this file")
    proc = k32.OpenProcess(0x0400 | 0x0010, False, pid)            # query, read memory
    if not proc:
        return "(couldn't open the process)"
    _init(proc)
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
    te = THREADENTRY32(); te.dwSize = ctypes.sizeof(te)
    tids = []
    ok = k32.Thread32First(snap, ctypes.byref(te))
    while ok:
        if te.th32OwnerProcessID == pid:
            tids.append(te.th32ThreadID)
        ok = k32.Thread32Next(snap, ctypes.byref(te))
    k32.CloseHandle(snap)
    parts = []
    for tid in tids:
        th = k32.OpenThread(THREAD_ALL, False, tid)
        if not th:
            continue
        try:
            if k32.SuspendThread(th) == 0xFFFFFFFF:
                continue
            try:
                frames = _walk(proc, th)
            finally:
                k32.ResumeThread(th)
        finally:
            k32.CloseHandle(th)
        parts.append(f"--- native thread {tid} \n" + "\n".join("  " + f for f in frames))
    return "\n".join(parts)


if __name__ == "__main__":
    print(stacks_of(int(sys.argv[1])))
