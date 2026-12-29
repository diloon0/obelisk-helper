"""How many rainbow floors each contract takes: data/contract_bombs.csv, a row per contract.

Auto Complete only takes the bars at the moment the Contracts menu opens (seen Dec 24: 175.9m of 99.99m owned, and the
contract still wasn't done until the menu was opened), so the helper opens it once after every rainbow bombing. When the
contract number has gone up, the bombings since the last time are what that contract took.

    python contracts.py       (the bombings per contract, ten contracts to a line)
"""
import os, statistics
import tracker

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "data", "contract_bombs.csv")
FIELDS = ["time", "contract", "rainbow_floors", "follow_up_bombs", "seconds", "floor", "bars_needed", "counted_from_start"]
JUMP = 60                 # contracts at once: more is a number read wrongly, not progress
GROUP, FEW = 10, 3        # contracts to a line of the summary; fewer than this say nothing about what's usual


class Tally:
    """Counts the rainbow floors bombed for the contract being farmed, and notes each finished one."""

    def __init__(self, log=print, path=None):
        self.log, self.path, self.rows = log, path or FILE, []        # rows: not in the file yet
        self.forget()

    def forget(self):
        """Contracts aren't being farmed any more: the next number seen is a new beginning."""
        self.number = self.floor = self.need = None
        self.begin(0.0, False)

    def begin(self, now, whole):
        self.floors, self.extra, self.t0, self.whole = 0, 0, now, whole

    def doubt(self):
        """You were in the game: bombs may have gone off, or contracts been finished, that weren't counted."""
        self.whole = False

    def bombed(self, follow_up=False):
        if follow_up:
            self.extra += 1
        else:
            self.floors += 1

    def seen(self, number, now, floor=None, need=None):
        """The contract number showing now. -> how many contracts were finished since the last look."""
        was, done = self.number, 0
        if was is not None and was < number <= was + JUMP:
            done = number - was
            yes = "yes" if self.whole else "no"
            self.rows.append({"time": tracker._ts(now), "contract": was, "rainbow_floors": self.floors, "follow_up_bombs": self.extra,
                              "seconds": round(now - self.t0) if self.t0 else "", "floor": self.floor or "",
                              "bars_needed": self.need or "", "counted_from_start": yes})
            for n in range(was + 1, number):          # there were enough bars for these already
                self.rows.append({"time": tracker._ts(now), "contract": n, "rainbow_floors": 0, "follow_up_bombs": 0,
                                  "seconds": 0, "floor": "", "bars_needed": "", "counted_from_start": yes})
            self.write()
            self.log(f"Contract {was} took {self.floors} rainbow floor{'' if self.floors == 1 else 's'}"
                     + (f" + {self.extra} follow-up bomb{'' if self.extra == 1 else 's'}" if self.extra else "")
                     + (f" ({round(now - self.t0)} s)" if self.t0 else "") + ("" if self.whole else ", at least (not counted from its start)")
                     + (f"; {done - 1} more had their bars already" if done > 1 else "") + f". Now {number}.")
        if number != was:
            self.number, self.floor, self.need = number, None, None
            self.begin(now, bool(done))
        self.floor, self.need = floor or self.floor, need or self.need
        return done

    def write(self):
        """If the file can't be written (open in Excel, say), the rows wait for the next contract."""
        try:
            while self.rows:
                tracker._append(self.path, FIELDS, self.rows[0])
                self.rows = self.rows[1:]
        except OSError:
            pass


def summary(rows):
    """The usual number of rainbow floors per ten contracts, and from where on it's two or more."""
    groups = {}
    for r in rows:
        if r["counted_from_start"] == "yes":
            groups.setdefault(int(r["contract"]) // GROUP * GROUP, []).append(int(r["rainbow_floors"]))
    if not groups:
        return "No contract has been counted from its start yet."
    out = ["contracts   finished   had the bars already   took 1 floor   2   3+   usual"]
    usual = {}
    for g, v in sorted(groups.items()):
        b = [x for x in v if x]                       # 0 = its bars were there already: says nothing about the bombs needed
        if len(b) >= FEW:
            usual[g] = statistics.median_low(b)
        out.append(f"{f'{g}-{g + GROUP - 1}':<12}{len(v):>8}{len(v) - len(b):>23}{b.count(1):>15}{b.count(2):>4}"
                   f"{sum(x > 2 for x in b):>5}{usual.get(g, '-'):>8}")
    top = max((x for v in groups.values() for x in v), default=0)
    for k in range(2, top + 1):                       # from the first ten on after which it never drops back below k
        at = [g for g in usual if all(usual[h] >= k for h in usual if h >= g)]
        if at:
            out.append(f"Usually {k} or more rainbow floors from about contract {min(at)}.")
    return "\n".join(out)


if __name__ == "__main__":
    print(summary(tracker.load(FILE)))
