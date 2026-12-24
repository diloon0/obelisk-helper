"""Changing the farming list from the phone.

Everything here runs on the helper's own thread, between two rounds (farming.Farm.order -> call). Every change says
which list it was meant for (rev): if the list moved on since the phone saw it, nothing happens - otherwise "Skip"
could hit the next task. A task's parts are checked by the same code as instructions from Augury (inbox.task).
"""
import json, zlib
import farming, farmtab, inbox, readers

CHANGED = "The list changed in the meantime. Have another look."


class Refused(Exception):
    """Nothing was changed; the text says why."""


def rev(farm):
    return f"{zlib.crc32(json.dumps([farm.tasks, farm.marks, farm.at, farm.finished, farm.on, farm.repeat]).encode()):08x}"


def choices():
    """What the form offers: the same as the Farming tab."""
    return {"kinds": [{"id": k, "name": n, "items": farming.items(k), "counts": farmtab.COUNTS.get(k, farmtab.COUNTS_ELSE),
                       "floor": k not in ("star", "contracts")} for k, n in farming.KINDS.items()],
            "bombs": [["none", farmtab.NO_BOMBS], ["rainbow", farmtab.RAINBOW]]
            + [["auto:" + b, farmtab.AUTO + n] for b, n in readers.BOMB_NAMES.items()], "last_floor": readers.LAST[2]}


def _task(d):
    try:
        return inbox.task(d)
    except inbox.Bad as e:
        raise Refused(str(e)[0].upper() + str(e)[1:] + ".") from None


def apply(farm, d):
    """Do what the phone asked. -> one line about it. Raises Refused."""
    if d.get("rev") != rev(farm):
        raise Refused(CHANGED)
    do, ts, at, last = d.get("do"), list(farm.tasks), farm.at, len(farm.tasks) - 1
    if do in ("switch", "repeat"):
        on = d.get("on")
        if type(on) is not bool:
            raise Refused("That didn't say on or off.")
        if do == "repeat":
            farm.set_repeat(on)
            return note(farm, f"repeating is {'on' if on else 'off'}")
        if on and not ts:
            raise Refused("Add a task first.")
        if on != farm.on:
            farm.switch(on)
        return note(farm, f"the list is {'on' if on else 'off'}")
    if do == "rewind":
        if not ts:
            raise Refused("The list is empty.")
        farm.rewind()
        return note(farm, "started the list over from the top")
    if do == "add":
        t = _task(d.get("task"))
        if len(ts) >= inbox.MAX_TASKS:
            raise Refused(f"The list is full ({inbox.MAX_TASKS} tasks).")
        first = d.get("where") == "next" and ts
        ts.insert(at + 1 if first else len(ts), t)
        farm.set_tasks(ts)
        return note(farm, f'added "{farming.title(t)}" ' + ("after the current task" if first else "at the bottom"))

    i = d.get("i")
    if type(i) is not int or not 0 <= i <= last:
        raise Refused(CHANGED)
    t, name = ts[i], farming.title(ts[i])
    if do == "skip":
        if i != at or not farm.on or farm.finished:
            raise Refused("Only the task that's being farmed can be skipped.")
        if at == last and not (farm.repeat and farm.worked):
            raise Refused("It's the last task, so there's nothing to go on to. Move another one below it first.")
        farm.skip()                                       # (says so in the log itself)
        return f'Skipped "{name}".'
    if do == "remove":
        if i == at and at == last and last:               # (the list would jump back to its first task)
            raise Refused("It's the last task, so there's nothing to go on to. Move another one below it first.")
        del ts[i]
        farm.set_tasks(ts)
        return note(farm, f'removed "{name}"')
    if do == "change":
        if i < at:
            raise Refused("That task is over. Move it below the current one first.")
        ts[i] = new = _task(d.get("task"))
        farm.set_tasks(ts)
        return note(farm, f'changed "{name}" to "{farming.title(new)}"')
    if do == "move":
        if i == at:
            raise Refused("That's the current task. Skip it first, then move it.")
        to, waiting, a = d.get("to"), i > at, at - (i < at)              # a = where the current task is without this one
        j = {"next": a + 1, "bottom": last, "up": i - 1 if waiting else None, "down": i + 1 if waiting else None}.get(to)
        if j is None or not a < j <= last:                # never above the current task: it would be passed over
            raise Refused("It can't go any further that way.")
        del ts[i]
        ts.insert(j, t)
        farm.set_tasks(ts)
        return note(farm, f'moved "{name}" ' + {"next": "to right after the current task", "bottom": "to the bottom"}.get(to, to))
    raise Refused("The helper doesn't know that button.")


def note(farm, text):
    farm.log(f"Farming: from the phone: {text}.")
    return text[0].upper() + text[1:] + "."
