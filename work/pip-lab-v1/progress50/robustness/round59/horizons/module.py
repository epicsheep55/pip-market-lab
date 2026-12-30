"""Classify paid carries without changing purchase terms or reusing skipped exits."""
from decimal import Decimal as D
from itertools import product

RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43", "r47",
         "r49", "r51", "r55")
CASES = tuple(product(RULES, ("kucoin", "binance"), ("0", "200")))
A, B, C, D_START, END = ("2025-08-01T00:00Z", "2025-12-01T00:00Z", "2026-04-01T00:00Z",
                        "2026-08-01T00:00Z", "2026-12-01T00:00Z")
PERIODS = {"B": (B, C), "C": (C, D_START), "D": (D_START, END), "T": (B, END)}
ZERO = D(0)


def accepted(row, blocked):
    # A commitment belongs to its original decision, even if paid later.
    t = row["decision"]
    if t < B:
        return True
    block = "B" if t < C else "C" if t < D_START else "D"
    return row["symbol"] != blocked[block]


def verify(rows):
    through = ""
    free = D(8)
    for row in rows:
        t, entry, sale = row["decision"], row["entry"], row["exit"]
        if not (A <= t < entry <= sale < END) or t <= through:
            raise ValueError("Overlapping, unordered or unresolved lot")
        through = sale
        debit, credit, net = (D(row[k]) for k in ("debit", "credit", "net"))
        if (not all(v.is_finite() for v in (debit, credit, net)) or not ZERO < debit <= free
                or credit < ZERO or credit - debit != net):
            raise ValueError("Inconsistent paid lot")
        free = free - debit + credit


def carried(rows, edge):
    return [r for r in rows if r["entry"] < edge <= r["exit"]]


def period(original, rows, left, right, blocked):
    initial = carried(original, left)
    opening = carried(rows, left)
    closing = carried(rows, right)
    debit_in = sum((D(r["debit"]) for r in opening), ZERO)
    debit_out = sum((D(r["debit"]) for r in closing), ZERO)
    buys = [r for r in rows if left <= r["entry"] < right]
    sales = [r for r in rows if left <= r["exit"] < right]
    inherited = sum((D(r["credit"]) - D(r["debit"]) for r in opening if r["exit"] < right), ZERO)
    realized = sum((D(r["net"]) for r in sales), ZERO)
    own_net = sum((D(r["net"]) for r in buys if r["exit"] < right), ZERO)
    flow = sum((D(r["credit"]) for r in sales), ZERO) - sum((D(r["debit"]) for r in buys), ZERO)
    if (len(opening) + len(buys) != len(sales) + len(closing)
            or realized != inherited + own_net or flow != realized + debit_in - debit_out):
        raise ValueError("Carry or settlement reconciliation failed")
    return dict(carry_in=len(opening), carry_out=len(closing),
                opening_debit=format(debit_in, "f"), closing_debit=format(debit_out, "f"),
                inherited_net=format(inherited, "f"),
                protected=sum(r["symbol"] == blocked for r in opening),
                skipped_carry=len(initial) - len(opening))


def audit(original, path):
    blocked = path["blocked"]
    if set(blocked) != {"B", "C", "D"} or path["control"] != original:
        raise ValueError("Missing block or changed control")
    verify(original)
    retained = [r for r in original if accepted(r, blocked)]
    if path["skip"] != retained:
        raise ValueError("Trade changed, incorrectly omitted or restored after skipping")
    verify(retained)
    return {name: {block: period(original, rows, left, right, blocked["B" if block == "T" else block])
                   for block, (left, right) in PERIODS.items()}
            for name, rows in (("control", original), ("skip", retained))}


def analyze(cases, paths):
    if set(cases) != set(CASES) or set(paths) != set(cases):
        raise ValueError("Expected all 52 full case pairs")
    return {"|".join(k): audit(cases[k], paths[k]) for k in CASES}
