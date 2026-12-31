"""The Controls tab on the phone: start / pause, and a fixed list of its settings.

Everything here runs on the window's own thread (app.App.poll) and goes through the window's own switches, so the desktop
shows the same and the same limits hold. What isn't in SECTIONS can't be changed from the phone.
"""
import bombs
from phone_list import Refused

FOLLOW_UPS = [["", "the same bombs"]] + [[k, n] for k, n in bombs.FLOOR_CHOICES.items()]
# a setting: (its name, what the page calls it, kind, the window's variable, what the window does after a change, limits / choices)
SECTIONS = [
    ("Shooting stars", "", [
        ("stars_on", "Tap shooting stars", "tick", "v_stars", "opts_changed", None)]),
    ("Rainbow bombing", "While the farming list is on, its task decides whether rainbow floors get bombed. The bombs chosen here are used.", [
        ("bomber_on", "Bomb rainbow floors", "tick", "v_bomber", "bomber_changed", None),
        ("transmuter", "Use the Transmuter Bomb", "tick", "v_b_trans", "bomber_changed", None),
        ("plenty", "Use the Bomb of Plenty", "tick", "v_b_plenty", "bomber_changed", None),
        ("infinity", "Use Infinity Bombs", "tick", "v_b_inf", "bomber_changed", None),
        ("bomb_inf_n", "How many Infinity Bombs", "number", "v_b_inf_n", "bomber_changed", (1, 20)),
        ("bomb_followup_s", "Seconds until the next try, if the floor is still there", "number", "v_fu_s", "bomber_changed", (5, 60)),
        ("bomb_followup", "Bomb for the next try", "choice", "v_fu", "bomber_changed", FOLLOW_UPS),
        ("bomb_by_drones", "Only while the drone-pause button is green", "tick", "v_bdrone", "bomber_changed", None)]),
    ("Chores", "", [
        ("lootbug_on", "Loot lootbugs", "tick", "v_bug", "chores_changed", None),
        ("lootbug_buy", "Buy All of their Game Speed 2x and Bomb Recharge 10x", "tick", "v_bugbuy", "chores_changed", None),
        ("freebie_on", "Claim the Store's Freebie Pack", "tick", "v_free", "chores_changed", None),
        ("freebie_every_min", "Minutes between freebies", "number", "v_every", "chores_changed", (10, 600)),
        ("barrage_on", "Fire all Infinity, D20, Battery, Cherry and Gem Bombs", "tick", "v_barr", "chores_changed", None),
        ("barrage_every_min", "Minutes between rounds of bombs", "number", "v_barr_every", "chores_changed", (1, 600)),
        ("gifts_on", "Collect the Christmas event's gift boxes", "tick", "v_gifts", "chores_changed", None),
        ("stats_export_on", "Export the game's stats to a file three times a day", "tick", "v_stats", "chores_changed", None)])]
FIELDS = {f[0]: f for _, _, fields in SECTIONS for f in fields}
BUTTONS = {"claim": ("Claim the freebie now", "claim_now"), "fire": ("Fire all the bombs now", "barrage_now")}      # under Chores


def layout():
    """What the page draws."""
    return {"sections": [{"title": t, "note": n, "fields": [{"key": k, "label": label, "kind": kind,
                          **({"limits": x} if kind == "number" else {"choices": x} if kind == "choice" else {})} for k, label, kind, _, _, x in fields],
                          "buttons": [[k, b[0]] for k, b in BUTTONS.items()] if t == "Chores" else []} for t, n, fields in SECTIONS]}


def values(s):
    """The settings as they are now (s = the helper's settings), with the window's defaults."""
    seq = s.get("bomb_seq", ["transmuter", "plenty"])
    return {"stars_on": s.get("stars_on", False), "bomber_on": s.get("bomber_on", False), "transmuter": "transmuter" in seq, "plenty": "plenty" in seq,
            "infinity": "purple" in seq, "bomb_inf_n": max(1, seq.count("purple") or int(s.get("bomb_inf_n", 1))),
            "bomb_followup_s": int(float(s.get("bomb_followup_s", 12))), "bomb_followup": s.get("bomb_followup", "purple"),
            "bomb_by_drones": s.get("bomb_by_drones", True), "lootbug_on": s.get("lootbug_on", True), "lootbug_buy": s.get("lootbug_buy", True),
            "freebie_on": s.get("freebie_on", True), "freebie_every_min": s.get("freebie_every_min", 50), "barrage_on": s.get("barrage_on", False),
            "barrage_every_min": s.get("barrage_every_min", 10), "gifts_on": s.get("gifts_on", True),
            "stats_export_on": s.get("stats_export_on", True)}


def apply(app, d):
    """Do what the phone asked. -> one line about it. Raises Refused."""
    do, eng = d.get("do"), app.engine
    if do in ("start", "pause"):
        if do == "start" and eng.savecheck.held:       # Start would mean "this save is right": that takes a look at the game
            raise Refused("The helper has stopped because the game may be on a different save. Have a look at the game first, and press Start there.")
        if eng.running != (do == "start"):
            app.toggle_running()
        return "The helper is running." if eng.running else "The helper is paused."
    if isinstance(do, str) and do in BUTTONS:
        if eng.savecheck.held:
            raise Refused("The helper has stopped, so it can't do that.")
        getattr(app, BUTTONS[do][1])()
        app.log(f"From the phone: {BUTTONS[do][0][0].lower() + BUTTONS[do][0][1:]}.")
        return "It does that as soon as it can: not while you're in the game."
    key, v = d.get("key"), d.get("value")
    if do != "set" or not isinstance(key, str) or key not in FIELDS:
        raise Refused("The helper doesn't know that setting.")
    _, label, kind, var, changed, x = FIELDS[key]
    if kind == "tick":
        if type(v) is not bool:
            raise Refused("That didn't say on or off.")
        new, said = v, "on" if v else "off"
    elif kind == "number":
        if type(v) is not int or not x[0] <= v <= x[1]:
            raise Refused(f"{label}: a whole number from {x[0]} to {x[1]}.")
        new = said = str(v)
    else:
        names = dict(x)
        if not isinstance(v, str) or v not in names:
            raise Refused("The helper doesn't know that bomb.")
        new, said = names[v] if v else "(the same bombs)", names[v]
    getattr(app, var).set(new)
    getattr(app, changed)()
    app.log(f"From the phone: {label}: {said}.")
    return f"{label}: {said}."
