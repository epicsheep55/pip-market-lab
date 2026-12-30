"""One-date omission by direct addition of retained settled sales."""
from datetime import date, datetime, timedelta
from fractions import Fraction
from itertools import product
from math import lcm

STARTS = {"full": date(2025, 8, 1), "restart": date(2026, 8, 1)}
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")
END = date(2026, 12, 1)


def dates(window):
    start = STARTS[window]
    return tuple(start + timedelta(days=i) for i in range((END - start).days))


def scan(rows, calendar):
    amounts = []
    for row in rows:
        entered = datetime.fromisoformat(row["entry"])
        if entered.utcoffset() != timedelta(0) or not calendar[0] <= entered.date() <= calendar[-1]:
            raise ValueError("Expected a UTC entry inside the recorded window")
        net = Fraction(row["credit"]) - Fraction(row["debit"])
        if net != Fraction(row["net"]):
            raise ValueError("Sale does not reconcile")
        amounts.append((entered.date(), net))
    # Scale exactly once per cell. Each trial re-adds the unchanged retained sales.
    scale = lcm(*(x.denominator for _, x in amounts))
    signed = [(d, x.numerator * (scale // x.denominator)) for d, x in amounts]
    if sum(x for _, x in signed) <= 0:
        return set()
    return {d for d in calendar if sum(x for day, x in signed if day != d) <= 0}


def analyze(cases):
    if set(cases) != set(product(STARTS, FEEDS, FEES)):
        raise ValueError("Expected eight separate histories")
    results = {}
    for window in STARTS:
        calendar = dates(window)
        singles = {(f, m): scan(cases[window, f, m], calendar) for f, m in product(FEEDS, FEES)}
        for fee in (*FEES, "all"):
            cells = {"|".join((window, f, m)): hits for (f, m), hits in singles.items()
                     if fee == "all" or fee == m}
            counts = {d: sum(d in hits for hits in cells.values()) for d in calendar}
            maximum = max(counts.values())
            results[window + "|" + fee] = dict(
                singles={k: [d.isoformat() for d in sorted(v)] for k, v in cells.items()},
                simultaneous=[d.isoformat() for d in calendar if counts[d] == len(cells)],
                max_hits=maximum,
                leaders=[d.isoformat() for d in calendar if maximum and counts[d] == maximum])
    return results
