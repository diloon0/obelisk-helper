"""Changing the farming list, from the phone or the window.

The window's Farming tab uses it, too. Everything here runs on the helper's own thread, between two rounds
(farming.Farm.order -> call). Every change names its task by id: if that one isn't there or isn't current any more, nothing
happens - otherwise "Skip" could hit the next task. A changed task also says which list it was meant for (rev). A task's
parts are checked by the same code as instructions from Augury (inbox.task).
"""
import json, zlib
import farming, farmtab, inbox, readers

CHANGED = "The list changed in the meantime. Have another look."


class Refused(Exception):
    """Nothing was changed; the text says why."""


def rev(farm):
    return f"{zlib.crc32(json.dumps([farm.tasks, farm.marks, farm.at, farm.finished, farm.on, farm.repeat, farm.ids, farm.skip_to]).encode()):08x}"


def choices():
    """What the form offers: the same as the Farming tab."""
    return {"kinds": [{"id": k, "name": n, "items": farming.items(k), "counts": farmtab.COUNTS.get(k, farmtab.COUNTS_ELSE),
                       "floor": k not in farming.OWN_FLOOR} for k, n in farming.KINDS.items()],
            "bombs": [["none", farmtab.NO_BOMBS], ["rainbow", farmtab.RAINBOW]]
            + [["auto:" + b, farmtab.AUTO + n] for b, n in readers.BOMB_NAMES.items()], "last_floor": readers.LAST[2]}


def _task(d):
    try:
        return inbox.task(d)
    except inbox.Bad as e:
        raise Refused(str(e)[0].upper() + str(e)[1:] + ".") from None


def apply(farm, d, who="from the phone"):
    """Do what the phone or the window asked. -> one line about it. Raises Refused.
    A task is named by its id, so it's the right one however the list has moved on since."""
    do, ts, at = d.get("do"), list(farm.tasks), farm.at
    say = lambda text: note(farm, text, who)      # noqa: E731
    if do in ("switch", "repeat"):
        on = d.get("on")
        if type(on) is not bool:
            raise Refused("That didn't say on or off.")
        if do == "repeat":
            farm.set_repeat(on)
            return say(f"repeating is {'on' if on else 'off'}")
        if on and not ts:
            raise Refused("Add a task first.")
        if on != farm.on:
            farm.switch(on)
        return say(f"the list is {'on' if on else 'off'}")
    if do == "skip_to":
        if d.get("to") not in ("next", "bottom"):
            raise Refused("That didn't say where to.")
        farm.set_skip_to(d["to"])
        return say("a skipped task now " + ("goes to the bottom" if farm.skip_to == "bottom" else "comes right after the next one"))
    if do == "rewind":
        if not ts:
            raise Refused("The list is empty.")
        farm.rewind()
        return say("started the list over from the top")
    if do == "add":
        t = _task(d.get("task"))
        if len(ts) >= inbox.MAX_TASKS:
            raise Refused(f"The list is full ({inbox.MAX_TASKS} tasks).")
        where = d.get("where") if ts and not farm.finished else "bottom"
        ts.insert(at + 1 if where in ("next", "now") else len(ts), t)
        farm.set_tasks(ts)
        if where == "now":
            farm.make_current(at + 1)
        return say(f'added "{farming.title(t)}" ' + {"now": "as the current task", "next": "as the next task"}.get(where, "at the bottom"))

    i = find(farm, d.get("id"))
    t, name, current = ts[i], farming.title(ts[i]), i == at and not farm.finished
    if do == "skip":
        if not current or not farm.on:
            raise Refused("Only the task that's being farmed can be skipped.")
        if not farm.skip():                               # (says so in the log itself)
            raise Refused("There's no other task to go on to. Add one first.")
        return f'Skipped "{name}".'
    if do == "remove":
        farm.remove(i)
        return say(f'removed "{name}"')
    if do == "current":
        if current:
            raise Refused("That's the current task already.")
        farm.make_current(i)
        return say(f'"{name}" is the current task now')
    if do == "place":                                     # above another task, or at the bottom
        j = None if d.get("before") is None else find(farm, d["before"])
        if j == i or j is not None and j < at + farm.finished:
            raise Refused(CHANGED)
        if farm.place(i, j):
            return say(f'"{farming.title(farm.task())}" is the current task now')
        return say(f'moved "{name}" ' + ("to the bottom" if j is None else f'above "{farming.title(ts[j])}"'))
    if do == "change":
        if d.get("rev") != rev(farm):                     # (its goal may be another one by now)
            raise Refused(CHANGED)
        if i < at or farm.finished:
            raise Refused("That task is over. Move it back into the list first.")
        ts[i] = new = _task(d.get("task"))
        farm.set_tasks(ts)
        return say(f'changed "{name}" to "{farming.title(new)}"')
    raise Refused("The helper doesn't know that button.")


def find(farm, i):
    at = farm.find(i) if type(i) is int else None
    if at is None:
        raise Refused(CHANGED)
    return at


def note(farm, text, who="from the phone"):
    farm.log(f"Farming: {who}: {text}.")
    return text[0].upper() + text[1:] + "."
