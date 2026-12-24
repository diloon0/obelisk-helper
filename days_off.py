"""Days off from the work-hours lock (holidays, vacation):

    python days_off.py add 2027-01-15                 one day
    python days_off.py add 2027-01-15 2027-01-19      every day from the first to the last
    python days_off.py remove 2027-01-15              make it a normal workday again
    python days_off.py list                           the days off that are set

This only asks: the lock takes the dates in within 2 minutes, and only for days that haven't started.
"""
import datetime, os, sys, time
import worklock

REQUESTS = os.path.join(worklock.LOCK_DIR, "requests")
MAX_DAYS = 60                    # longest stretch in one go (catches a mistyped year)


def dates(args):
    first = datetime.date.fromisoformat(args[0])
    last = datetime.date.fromisoformat(args[1]) if len(args) > 1 else first
    n = (last - first).days + 1
    if not 1 <= n <= MAX_DAYS:
        raise ValueError(f"that's {n} days; it has to be 1 to {MAX_DAYS}")
    return [first + datetime.timedelta(days=i) for i in range(n)]


def ask(sign, days):
    name = os.path.join(REQUESTS, f"{time.time_ns()}")
    with open(name + ".tmp", "w", encoding="ascii") as f:
        f.writelines(f"{sign}{d.isoformat()}\n" for d in days)
    os.rename(name + ".tmp", name + ".txt")      # the lock only reads finished .txt files


def main(args):
    if args == ["list"]:
        for d in sorted(worklock.days_off()):
            print(datetime.date.fromisoformat(d).strftime("%a %b %d %Y"))
        if not worklock.days_off():
            print("No days off are set.")
        return 0
    if len(args) not in (2, 3) or args[0] not in ("add", "remove"):
        print(__doc__)
        return 1
    try:
        days = dates(args[1:])
    except ValueError as e:
        print(f"Couldn't read the dates: {e}")
        return 1
    if args[0] == "add" and days[0] <= datetime.date.today():
        print("A day off has to be added before that day starts.")
        return 1
    if not os.path.isdir(REQUESTS):
        print("The lock on this computer doesn't know about days off yet (run update_lock.ps1).")
        return 1
    ask("+" if args[0] == "add" else "-", days)
    print(f"Asked: {args[0]} {', '.join(d.strftime('%a %b %d') for d in days)}. Check with 'list' in 2 minutes.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
