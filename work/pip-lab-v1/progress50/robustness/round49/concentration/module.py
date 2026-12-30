"""Signed coin totals over four-month windows of recorded UTC settlements."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D, localcontext
from itertools import product


CELLS = tuple(product(("kucoin", "binance"), ("0", "200")))
MONTHS = tuple(f"{year}-{month:02d}" for year, months in
               ((2025, range(8, 13)), (2026, range(1, 12))) for month in months)


def dollars(x):
    return format(x, "f") if x else "0"


def windows(rows):
    buckets = {m: [] for m in MONTHS}
    seen = set()
    for r in rows:
        stamp = r["exit"]
        when = datetime.strptime(stamp, "%Y-%m-%dT%H:00Z")
        if stamp[:7] not in buckets or when.strftime("%Y-%m-%dT%H:00Z") != stamp:
            raise ValueError("Invalid UTC settlement")
        symbol = r["symbol"]
        if not symbol or symbol != symbol.upper() or (stamp, symbol) in seen:
            raise ValueError("Invalid symbol or duplicate settlement")
        seen.add((stamp, symbol))
        credit, debit, net = (D(r[k]) for k in ("credit", "debit", "net"))
        if not all(x.is_finite() for x in (credit, debit, net)) or credit - debit != net:
            raise ValueError("Incomplete or inconsistent sale")
        buckets[stamp[:7]].append((symbol, credit, debit, net))

    results = {}
    for index, start in enumerate(MONTHS[:-3]):
        sales = [s for month in MONTHS[index:index+4] for s in buckets[month]]
        totals = defaultdict(D)
        for symbol, credit, debit, _ in sales:
            totals[symbol] += credit - debit
        positive = [s for s in totals if totals[s] > 0]
        coin = min(positive, key=lambda s: (-totals[s], s), default="")
        amount = totals.get(coin, D(0))
        retained = sum((net for s, _, _, net in sales if s != coin), D(0))
        if retained != sum(totals.values(), D(0)) - amount:
            raise ValueError("Direct exclusion and subtraction differ")
        results[start] = dict(coin=coin, coin_net=dollars(amount),
                              less_coin=dollars(retained), up_coins=len(positive))
    return results


def analyze(cases):
    if set(cases) != set(CELLS):
        raise ValueError("Expected four feed and charge combinations")
    with localcontext() as context:
        context.prec = 60
        return {"|".join(k): windows(cases[k]) for k in CELLS}
