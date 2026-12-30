"""Maximum number of compatible fixed lots. Funding and net are separate checks."""
from datetime import date, datetime


def _count(ordered, omit_zec):
    last_exit = None
    total = 0
    for end, decision, symbol in ordered:
        if omit_zec and symbol == "ZEC":
            continue
        if last_exit is None or decision > last_exit:
            total += 1
            last_exit = end
    return total


def analyze(eligible):
    results = {}
    starts = {"full": date(2025, 8, 1), "restart": date(2026, 8, 1)}
    for case, lots in eligible.items():
        days = (date(2026, 12, 1) - starts[case[0]]).days
        # At 25 hours from review to scheduled exit, the next six-hour slot
        # is 30 hours later. This benchmark deliberately omits early stops.
        scheduled = len(range(0, days * 24 - 25, 30))
        ordered = sorted((datetime.fromisoformat(row["exit"]),
                          datetime.fromisoformat(row["decision"]), row["symbol"])
                         for row in lots)
        if any(end <= decision for end, decision, _ in ordered):
            raise ValueError("invalid appointment interval")
        results["|".join(case)] = dict(
            count=_count(ordered, False), count_no_zec=_count(ordered, True),
            day_slots=days, unstopped_grid_cap=scheduled)
    return results
