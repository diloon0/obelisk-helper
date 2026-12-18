"""Windows notifications (the pop-ups in the corner that also stay in the notification centre).

Each kind can be switched on or off on the Controls tab; all start off. They're silent: the
helper's own chimes already make the sound. They show as "Obelisk Helper" with its icon because
the Start menu shortcut (icon/make_shortcut.ps1) registers the helper's app ID with Windows;
without that shortcut Windows would drop them, so then they're sent under Python's name instead.
"""
import os, threading

HERE = os.path.dirname(os.path.abspath(__file__))
APP_ID = "ObeliskHelper.App"
ICON = os.path.join(HERE, "icon", "obelisk_helper.png")
SHORTCUT = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs",
                        "Obelisk Helper.lnk")

# (setting key, label on the Controls tab)
KINDS = [("floors", "Rainbow / golden floor spotted"),
         ("deep_sea", "The mine reaches the Deep-Sea zone (each time it gets there from another zone)"),
         ("wave_alert", "Wave alert reached (set on the Runs page)"),
         ("best_wave", "New best wave"),
         ("milestones", "Resource milestone reached"),
         ("needs_you", "Something needs you (a popup or screen the helper can't handle)")]


def enabled(settings, kind):
    return bool(settings.get("notify", {}).get(kind, False))


def send(title, body=""):
    """Show a notification without holding up the caller. Never raises."""
    def run():
        try:
            from win11toast import notify
            app_id = APP_ID if os.path.exists(SHORTCUT) else "Python"
            notify(title, body, icon={"src": ICON, "placement": "appLogoOverride"} if os.path.exists(ICON) else None,
                   audio="silent", app_id=app_id)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()
