"""The freeze recorder must never freeze the program itself (it did, until Dec 23 2026: pausing a thread that
held Python's lock). Records 12 times while other threads hammer Windows calls.   python tests/test_hangdump.py"""
import ctypes, faulthandler, os, sys, threading
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hangdump      # noqa: E402

sys.setswitchinterval(0.001)
faulthandler.dump_traceback_later(45, exit=True)
u = ctypes.windll.user32


def work():
    r = (ctypes.c_long * 4)()
    while True:
        u.GetWindowRect(u.GetDesktopWindow(), r)


names = {}
for i in range(3):
    w = threading.Thread(target=work, daemon=True)
    w.start()
    names[w.native_id] = f"worker{i}"
for i in range(12):
    s = hangdump.native_stacks(names)
    assert "worker1" in s and "python313!" in s, s[:500]
try:
    hangdump.stacks_of(os.getpid())
    raise SystemExit("it may not run from inside")
except ValueError:
    pass
print("freeze recorder: 12 reports, no freeze", flush=True)
os._exit(0)
