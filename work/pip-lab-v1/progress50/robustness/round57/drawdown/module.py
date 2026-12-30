"""Reconstruct spendable cash from purchase and sale events, carrying open lots."""
from datetime import datetime
from decimal import Decimal as D


EDGES = ("2025-08-01T00:00Z", "2025-12-01T00:00Z", "2026-04-01T00:00Z",
         "2026-08-01T00:00Z", "2026-12-01T00:00Z")


def _account(rows):
    events = []
    for i, row in enumerate(sorted(rows, key=lambda r: r["entry"])):
        entry, sale = row["entry"], row["exit"]
        debit, credit = D(row["debit"]), D(row["credit"])
        if (not EDGES[0] <= entry <= sale < EDGES[-1]
                or any(datetime.strptime(t, "%Y-%m-%dT%H:00Z").strftime("%Y-%m-%dT%H:00Z") != t
                       for t in (entry, sale))):
            raise ValueError("missing or out-of-range transaction")
        if not debit.is_finite() or not credit.is_finite() or debit <= 0 or credit < 0:
            raise ValueError("invalid cash movement")
        if credit - debit != D(row["net"]):
            raise ValueError("incorrect net")
        # Sequence number keeps an acquisition ahead of its own same-hour stop.
        events.extend(((entry, i, 0, debit, row), (sale, i, 1, credit, row)))
    events.sort()
    cash, pending, locked, position = D(8), None, D(0), 0
    result = {}
    for name, right in zip("ABCD", EDGES[1:]):
        opening = minimum = cash
        carried = locked
        debits = credits = realized = D(0)
        buys = sales = 0
        while position < len(events) and events[position][0] < right:
            _, trade, is_sale, amount, row = events[position]
            position += 1
            if is_sale:
                if pending != trade:
                    raise ValueError("unmatched sale")
                cash += amount
                credits += amount
                realized += D(row["net"])
                sales += 1
                if cash != D(row["settled"]):
                    raise ValueError("settled balance mismatch")
                pending, locked = None, D(0)
            else:
                if pending is not None or amount > cash:
                    raise ValueError("overlapping or unfunded purchase")
                pending, locked = trade, amount
                cash -= amount
                debits += amount
                buys += 1
            minimum = min(minimum, cash)
        change = cash - opening
        if change != realized + carried - locked or change != credits - debits:
            raise ValueError("block cash change mismatch")
        amounts = dict(free_open=opening, free_close=cash, free_change=change,
                       min_free=minimum, debits=debits, credits=credits, turnover=credits + debits)
        result[name] = {k: format(v, "f") for k, v in amounts.items()}
        result[name].update(buys=buys, sales=sales)
    if pending is not None or position != len(events):
        raise ValueError("unresolved final transaction")
    return result


def analyze(cases):
    return {"|".join(key): _account(rows) for key, rows in sorted(cases.items())}
