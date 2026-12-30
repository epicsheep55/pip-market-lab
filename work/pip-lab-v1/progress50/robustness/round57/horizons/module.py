"""Classify commitments and paid positions immediately before UTC boundaries."""
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product

RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43", "r47",
         "r49", "r51", "r55")
CASES = tuple(product(RULES, ("kucoin", "binance"), ("0", "200")))
EDGES = tuple(datetime.fromisoformat(day + "T00:00Z") for day in
              ("2025-08-01", "2025-12-01", "2026-04-01", "2026-08-01", "2026-12-01"))
HOUR = timedelta(hours=1)
ZERO = D(0)


def timestamp(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timedelta(0) or stamp.minute or stamp.second or stamp.microsecond:
        raise ValueError("Expected an exact UTC hour")
    return stamp


def lots(rule, sales):
    records = []
    previous = None
    settled = D(8)
    for r in sales:
        d, buy, sale = (timestamp(r[k]) for k in ("decision", "entry", "exit"))
        if r.get("window", "full") != "full" or not EDGES[0] <= d < buy <= sale < EDGES[-1]:
            raise ValueError("Wrong window or unresolved sale")
        if previous is not None and d <= previous:
            raise ValueError("Decision made during an open holding")
        previous = sale
        if d.hour % 6 or buy - d != (2 if rule == "r51" else 1) * HOUR:
            raise ValueError("Wrong decision hour or purchase delay")
        hours = (sale - buy) // HOUR
        valid = (r["reason"] == "time" and (hours == 24 or (rule == "r43" and hours == 48))
                 or r["reason"] == "stop" and hours < (48 if rule == "r43" else 24)
                 or r["reason"] == "early" and rule == "r35" and hours == 7)
        if not valid:
            raise ValueError("Unsupported sale interval")
        debit, credit, net = (D(r[k]) for k in ("debit", "credit", "net"))
        if (not all(x.is_finite() for x in (debit, credit, net)) or not 0 < debit <= settled
                or credit < 0 or credit - debit != net):
            raise ValueError("Invalid settlement amounts")
        settled += net
        if settled != D(r["settled"]):
            raise ValueError("Unreconciled sale")
        records.append((d, buy, sale, debit, credit))
    return records


def boundary(records, edge):
    pending = sum(d < edge <= buy for d, buy, *_ in records)
    held = [(debit, sale, credit) for _, buy, sale, debit, credit in records if buy < edge <= sale]
    if pending + len(held) > 1:
        raise ValueError("Multiple positions span a boundary")
    return pending, len(held), sum((x[0] for x in held), ZERO)


def blocks(records):
    edges = [boundary(records, t) for t in EDGES]
    if any(edges[0]) or any(edges[-1]):
        raise ValueError("Unexpected initial or terminal exposure")
    out = {}
    for i, name in enumerate("ABCD"):
        left, right = EDGES[i:i+2]
        unpaid_in, carry_in, opening = edges[i]
        unpaid_out, carry_out, closing = edges[i+1]
        inherited = realized = cash_change = ZERO
        buys = sales = 0
        for _, buy, sale, debit, credit in records:
            if left <= buy < right:
                buys += 1
                cash_change -= debit
            if left <= sale < right:
                sales += 1
                cash_change += credit
                realized += credit - debit
                if buy < left:
                    inherited += credit - debit
        if (carry_in + buys != carry_out + sales or
                cash_change != realized + opening - closing):
            raise ValueError("Lot or available cash continuity failed")
        out[name] = dict(unpaid_in=unpaid_in, unpaid_out=unpaid_out, carry_in=carry_in,
                         carry_out=carry_out, outstanding_in=format(opening, "f"),
                         outstanding_out=format(closing, "f"), inherited_net=format(inherited, "f"))
    return out


def analyze(cases):
    if set(cases) != set(CASES):
        raise ValueError("Expected all 52 full-history cases")
    return {"|".join(k): blocks(lots(k[0], cases[k])) for k in CASES}
