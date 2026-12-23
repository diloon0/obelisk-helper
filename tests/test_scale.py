"""The helper's working thread must see real pixels, whatever scale the screen had when it started.
python tests/test_scale.py"""
import ctypes, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.argv = ["x", "--no-lock"]
import app      # noqa: E402
import event_collector as ec      # noqa: E402

u = ctypes.windll.user32
aware = lambda: u.GetAwarenessFromDpiAwarenessContext(ctypes.c_void_p(u.GetThreadDpiAwarenessContext()))
u.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
seen = {}


def tick(self, now):
    seen["tick"], seen["dpi"] = aware(), ec._my_dpi(u.GetDesktopWindow())
    self.stop_flag = True


app.Engine.tick = tick
e = app.Engine({"obs_autostart": False, "work_lock": False})
e.start(); e.join(10)
assert seen.get("tick") == 2, seen
assert aware() == 1, "the window's own thread must stay as it was"
print("real pixels: the working thread has them, the window's thread is unchanged; scale", seen["dpi"], flush=True)
os._exit(0)
