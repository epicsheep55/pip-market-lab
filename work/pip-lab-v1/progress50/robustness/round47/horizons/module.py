"""Reconcile spendable cash to booked trades at half-open UTC boundaries."""
from decimal import Decimal as D
from itertools import product

RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")
SETTINGS = tuple(product(RULES, ("kucoin", "binance"), ("0", "200")))
BOUNDS = ("2025-08-01T00:00Z", "2025-12-01T00:00Z", "2026-04-01T00:00Z",
          "2026-08-01T00:00Z", "2026-12-01T00:00Z")
ZERO = D(0)


def cash(value):
    if not value.is_finite():
        raise ValueError("Nonfinite ledger amount")
    return format(value, "f")


def timeline(rows, restart=False):
    boundaries = BOUNDS[-2:] if restart else BOUNDS
    events = []
    last_exit = ""
    for row in rows:
        decision, entry, end = row["decision"], row["entry"], row["exit"]
        if not (boundaries[0] <= decision < entry <= end < boundaries[-1]) or entry <= last_exit:
            raise ValueError("Invalid trade order, incomplete sale or wrong window")
        last_exit = end
        debit, credit, net = (D(row[k]) for k in ("debit", "credit", "net"))
        if not all(x.is_finite() for x in (debit, credit, net)) or debit <= 0 or credit < 0 or credit - debit != net:
            raise ValueError("Invalid purchase or settlement amount")
        # One open lot. Append in ledger order so an immediate stop still locks the debit first.
        events.append((entry, -debit, row))
        events.append((end, credit, row))

    free = settled = D(8)
    holding = None
    i = 0
    result = {}
    for block, left, right in zip("R" if restart else "ABCD", boundaries[:-1], boundaries[1:], strict=True):
        opening = low = free
        carry = holding
        debit_in = D(carry["debit"]) if carry else ZERO
        pending = [r for r in rows if r["decision"] < left <= r["entry"]]
        if len(pending) > 1 or opening + debit_in != settled:
            raise ValueError("Inconsistent opening position")
        realized = flow = ZERO
        while i < len(events) and events[i][0] < right:
            time, amount, trade = events[i]
            i += 1
            if time < left:
                raise ValueError("Event before block")
            free += amount
            flow += amount
            low = min(low, free)
            if free < 0:
                raise ValueError("Unfunded purchase")
            if amount < 0:
                if holding is not None:
                    raise ValueError("Overlapping purchases")
                holding = trade
            else:
                if holding is not trade:
                    raise ValueError("Unmatched sale")
                holding = None
                realized += D(trade["net"])
                settled += D(trade["net"])
                if free != settled or free != D(trade["settled"]):
                    raise ValueError("Recorded settled balance differs from cash")
        debit_out = D(holding["debit"]) if holding else ZERO
        if free + debit_out != settled or flow != free - opening or flow != realized + debit_in - debit_out:
            raise ValueError("Cash-flow identity failed")
        result[block] = dict(
            opening=cash(opening), closing=cash(free), debit_in=cash(debit_in),
            debit_out=cash(debit_out), min_cash=cash(low), flow=cash(flow),
            carry_symbol=carry["symbol"] if carry else "",
            carry_entry=carry["entry"] if carry else "", carry_exit=carry["exit"] if carry else "",
            carry_net=cash(D(carry["net"])) if carry and carry["exit"] < right else "0",
            pending_symbol=pending[0]["symbol"] if pending else "",
            pending_decision=pending[0]["decision"] if pending else "",
            pending_entry=pending[0]["entry"] if pending else "")
    if i != len(events) or holding is not None:
        raise ValueError("Terminal position unresolved")
    return result


def analyze(cases):
    if set(cases) != {(r, w, f, m) for r, f, m in SETTINGS for w in ("full", "restart")}:
        raise ValueError("Expected all 72 ledgers")
    return {"|".join((r, f, m)): {**timeline(cases[r, "full", f, m]),
                                  **timeline(cases[r, "restart", f, m], restart=True)}
            for r, f, m in SETTINGS}
