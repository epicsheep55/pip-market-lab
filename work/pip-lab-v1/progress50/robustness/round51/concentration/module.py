"""Minimal number of positive UTC entry dates needed to erase each net gain."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D, localcontext
from itertools import product


KEYS = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))


def dollars(x):
    return format(x, "f") if x else "0"


def cutoff(window, rows):
    start = "2025-08-01" if window == "full" else "2026-08-01"
    days = defaultdict(D)
    credits = debits = D(0)
    for r in rows:
        stamp = r["entry"]
        dt = datetime.strptime(stamp, "%Y-%m-%dT%H:00Z")
        day = stamp[:10]
        if dt.strftime("%Y-%m-%dT%H:00Z") != stamp or not start <= day < "2026-12-01":
            raise ValueError("Invalid UTC entry time")
        credit, debit, net = (D(r[k]) for k in ("credit", "debit", "net"))
        if not all(v.is_finite() for v in (credit, debit, net)) or credit - debit != net:
            raise ValueError("Unreconciled settlement")
        days[day] += net
        credits += credit
        debits += debit
    total = credits - debits
    if sum(days.values(), D(0)) != total:
        raise ValueError("Date contributions differ from ledger")
    ranked = sorted((day for day in days if days[day] > 0), key=lambda d: (-days[d], d))
    dates = []
    before = after = total
    for day in ranked:
        if after <= 0:
            break
        before, after = after, after - days[day]
        dates.append(day)
    if after > 0 or (dates and before <= 0):
        raise ValueError("Invalid erasure threshold")
    erased = set(dates)
    retained = sum((D(r["net"]) for r in rows if r["entry"][:10] not in erased), D(0))
    if retained != after:
        raise ValueError("Direct filtering differs from date subtraction")
    tie_n = tie_used = 0
    if dates:
        edge = days[dates[-1]]
        tie_n = sum(days[d] == edge for d in ranked)
        tie_used = sum(days[d] == edge for d in dates)
    return dict(k=len(dates), before=dollars(before), after=dollars(after), tie_n=tie_n,
                tie_used=tie_used, dates=dates, date_n=len(days), positive_dates=len(ranked))


def analyze(cases):
    if set(cases) != set(KEYS):
        raise ValueError("Expected eight supplied ledgers")
    with localcontext() as ctx:
        ctx.prec = 60
        return {"|".join(key): cutoff(key[0], cases[key]) for key in KEYS}
