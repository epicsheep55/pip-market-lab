"""No-money upper bound. No score or subsequent price reaches account decisions."""
from itertools import combinations
from typing import NamedTuple
from datetime import date

from engine import PERIOD, days, require


class Occupancy(NamedTuple):
    ticker: str
    through: date
    open_exit: bool


def interval(panel, schedule, entry, last, name):
    """Exact deterministic exit for one independently selected entry."""
    bar = panel[name]
    stop = 85 * bar[entry].o
    for day in days(entry, last):
        if day > entry:
            if 100 * bar[day].o <= stop:
                return day, "gap"
            if day in schedule and name not in schedule[day].retain:
                return day, "trend"
        if 100 * bar[day].l <= stop:
            return day, "stop"
    return last, "end"


def maximum(options):
    """Each state keeps only future slot restrictions and the longest prefix.

    Value is a tuple of selected (date, ticker) pairs, all ultimately sold.
    If two prefixes produce identical restrictions on future choices, extending
    the longer prefix is always at least as good as extending the shorter one.
    This is exact only for the hindsight maximum with all funding tests removed.
    """
    states = {(): ()}
    peak = 1
    transitions = 0
    for day, candidates in sorted(options.items()):
        frontier = {}
        for restrictions, witness in states.items():
            # A gap or review sale releases a place before buying. Its ticker
            # remains blocked for this date. Low stops occur after new buys.
            forbidden = {o.ticker for o in restrictions if o.through >= day}
            survivors = tuple(o for o in restrictions if
                              o.through > day or (o.through == day and not o.open_exit))
            available = [o for o in candidates if o.ticker not in forbidden]
            for count in range(min(len(available), 3-len(survivors)) + 1):
                for subset in combinations(available, count):
                    transitions += 1
                    state = tuple(sorted(survivors + subset))
                    if state not in frontier or len(frontier[state]) < len(witness) + count:
                        frontier[state] = witness + tuple((day, o.ticker) for o in subset)
        states = frontier
        peak = max(peak, len(states))
    return max(states.values(), key=len), peak, transitions


def bound(panel, window, schedule):
    last = PERIOD[window][1]
    options = {}
    exits = {}
    for day, sig in sorted(schedule.items()):
        options[day] = []
        if sig.breadth >= 6:
            for name in sig.choices:
                end, reason = interval(panel, schedule, day, last, name)
                options[day].append(Occupancy(name, end, reason in ("gap", "trend")))
                exits[(day, name)] = (end, reason)
    witness, peak, transitions = maximum(options)
    require(len(set(witness)) == len(witness), "duplicate witness")
    # Reconstruct peak occupancy without relying on the DP's state encoding.
    for day in schedule:
        occupied = []
        for start, name in witness:
            end, reason = exits[(start, name)]
            if start <= day <= end:
                if day == end and reason in ("gap", "trend"):
                    require((day, name) not in witness, "same-day re-entry in witness")
                else:
                    occupied.append(name)
        require(len(set(occupied)) == len(occupied) <= 3, "witness overlap")
    result = dict(window=window, ceiling=len(witness), reviews=len(schedule),
                  breadth_pass=sum(s.breadth >= 6 for s in schedule.values()),
                  opportunities=len(exits), max_states=peak, transitions=transitions,
                  minimum_shortfall=max(0, 100-len(witness)))
    selected = set(witness)
    detail = [dict(window=window, entry=str(d), ticker=n, exit=str(end), reason=reason,
                   selected=int((d, n) in selected)) for (d, n), (end, reason) in exits.items()]
    return result, detail
