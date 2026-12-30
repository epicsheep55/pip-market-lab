"""First successful prefix in the frozen calendar order. No path search."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from fractions import Fraction


def _calendar(rows):
    days = defaultdict(Decimal)
    for row in rows:
        date = datetime.strptime(row["entry"], "%Y-%m-%dT%H:00Z").date().isoformat()
        value = Decimal(row["credit"]) - Decimal(row["debit"])
        if not value.is_finite() or value != Decimal(row["net"]):
            raise ValueError("unverified recorded net")
        days[date] += value
    return dict(days)


def _amounts(values):
    return {k: format(v, "f") for k, v in values.items()}


def _prefix(panel, dates):
    gain = {k: sum(days.values(), Decimal(0)) for k, days in panel.items()}
    positive = {k: Fraction(v) for k, v in gain.items() if v > 0}
    if not positive:
        return dict(upper=0, dates=[], before=_amounts(gain), after=_amounts(gain))

    def score(date):
        return sum(min(1, max(0, Fraction(panel[k].get(date, 0)) / v))
                   for k, v in positive.items())

    # Fixed denominators. Equal exact scores use ascending calendar date.
    order = sorted(dates, key=lambda d: (-score(d), d))
    before = gain
    for size, date in enumerate(order, 1):
        after = {k: value - panel[k].get(date, 0) for k, value in before.items()}
        if all(v <= 0 for v in after.values()):
            return dict(upper=size, dates=order[:size], before=_amounts(before), after=_amounts(after))
        before = after
    return dict(upper=None, dates=[])


def analyze(cases):
    calendars = {k: _calendar(rows) for k, rows in cases.items()}
    results = {}
    for window in ("full", "restart"):
        for micro in ("0", "200", "all"):
            charges = ("0", "200") if micro == "all" else (micro,)
            keys = [(window, feed, cost) for feed in ("binance", "kucoin") for cost in charges]
            panel = {"|".join(k): calendars[k] for k in keys}
            sets = [set(days) for days in panel.values()]
            results[f"{window}|{micro}"] = dict(union=_prefix(panel, set.union(*sets)),
                                                common=_prefix(panel, set.intersection(*sets)))
    return results
