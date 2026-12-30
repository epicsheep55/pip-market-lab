"""Split realized sales by entry date, separately from retained settled cash."""
from decimal import Decimal


_BOUNDS = ("2025-08-01T00:00Z", "2025-12-01T00:00Z", "2026-04-01T00:00Z",
           "2026-08-01T00:00Z", "2026-12-01T00:00Z")


def _ledger(sales, start):
    cash = Decimal(8)
    rows = []
    for r in sales:
        entry, exit_time = r["entry"], r["exit"]
        if not start <= entry <= exit_time < _BOUNDS[-1] or (rows and entry < rows[-1][1]):
            raise ValueError("sale outside window or overlapping purchase")
        debit, credit = Decimal(r["debit"]), Decimal(r["credit"])
        gain = credit - debit
        if not gain.is_finite() or gain != Decimal(r["net"]):
            raise ValueError("unreconciled net")
        cash += gain
        if cash != Decimal(r["settled"]):
            raise ValueError("unreconciled settled cash")
        rows.append((entry, exit_time, debit, gain))
    return rows, cash


def _panel(full, restart):
    f, full_end = _ledger(full, _BOUNDS[0])
    r, reset_end = _ledger(restart, _BOUNDS[3])
    blocks, totals = {}, {}
    for i, letter in enumerate("ABCDR"):
        j = min(i, 3)
        left, right = _BOUNDS[j:j + 2]
        rows = r if letter == "R" else f
        carried = [v for e, x, _, v in rows if e < left <= x < right]
        within = [v for e, x, _, v in rows if left <= e <= x < right]
        a, b = sum(carried, Decimal(0)), sum(within, Decimal(0))
        totals[letter] = a + b
        blocks[letter] = dict(inherited_net=str(a), inherited_n=len(carried),
                              within_net=str(b), within_n=len(within),
                              sign_change=a + b > 0 and b <= 0)
    prior = sum(totals[k] for k in "ABC")
    opening = Decimal(8) + prior
    outstanding = sum((debit for e, x, debit, _ in f if e < _BOUNDS[3] <= x), Decimal(0))
    delta = totals["D"] - totals["R"]
    end_delta = full_end - reset_end
    within_delta = Decimal(blocks["D"]["within_net"]) - Decimal(blocks["R"]["within_net"])
    if (opening + totals["D"] != full_end or end_delta != prior + delta
            or delta != Decimal(blocks["D"]["inherited_net"]) + within_delta):
        raise ValueError("full and restart balances do not reconcile")
    return dict(prior=str(prior), end_delta=str(end_delta), delta=str(delta), blocks=blocks,
                opening_settled=str(opening), opening_debit=str(outstanding),
                opening_spendable=str(opening - outstanding), within_delta=str(within_delta))


def analyze(cases):
    panels = {}
    for (rule, window, feed, micro), sales in cases.items():
        panels.setdefault("|".join((rule, feed, micro)), {})[window] = sales
    if any(set(pair) != {"full", "restart"} for pair in panels.values()):
        raise ValueError("expected both full and restart ledgers")
    return {name: _panel(pair["full"], pair["restart"]) for name, pair in sorted(panels.items())}
