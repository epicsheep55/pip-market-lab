"""Delete exactly one largest strictly profitable sale per fixed ledger, if any."""
from datetime import datetime
from decimal import Decimal
from itertools import product


def _key(row):
    return tuple(row[k] for k in ("window", "signal", "execution", "mode", "micro"))


def _money(s):
    d = Decimal(s)
    if not d.is_finite():
        raise ValueError("non-finite amount")
    return d


def _delete(rows):
    # Resolve equal winners by earliest decision, then symbol. Never delete a loss.
    winner = min((r for r in rows if r[0] > 0), key=lambda r: (-r[0], r[1], r[2]), default=None)
    cash = Decimal(8) + sum(r[0] for r in rows)
    remaining = Decimal(8) + sum(r[0] for r in rows if r is not winner)
    return cash, remaining, winner


def check(accounts, sales, reviews):
    windows, feeds = ("full", "restart"), ("kucoin", "binance")
    modes, charges = ("daily", "continuation"), ("0", "200")
    grouped = {k: [] for k in product(windows, feeds, feeds, modes, charges)}
    by_key = {_key(a): a for a in accounts}
    if len(accounts) != len(by_key) or set(by_key) != set(grouped):
        raise ValueError("missing, duplicate or unknown account")
    for row in sales:
        key = _key(row)
        net = _money(row["net"])
        if net != _money(row["credit"]) - _money(row["debit"]):
            raise ValueError(("net mismatch", key))
        decision, symbol, exit_time = row["decision"], row["symbol"], row["exit"]
        if not symbol or datetime.fromisoformat(decision) >= datetime.fromisoformat(exit_time):
            raise ValueError(("invalid event", key))
        grouped[key].append((net, decision, symbol, exit_time))

    winners, full = {}, {}
    for key, rows in grouped.items():
        a = by_key[key]
        if int(a["missing"]) or int(a["unresolved"]) or int(a["sales"]) != len(rows):
            raise ValueError(("incomplete ledger", key))
        if len({r[1] for r in rows}) != len(rows):
            raise ValueError(("duplicate decision", key))
        cash, remaining, winner = _delete(rows)
        if cash != _money(a["cash"]) or remaining != _money(a["no_best"]):
            raise ValueError(("cash mismatch", key))
        winners[key] = winner
        window, signal, execution, mode, micro = key
        if window == "full" and signal == execution and mode == "continuation":
            full[f"{signal}/{micro}"] = str(remaining)

    pairs = {}
    for window, mode, micro in product(windows, modes, charges):
        left, right = (winners[window, f, f, mode, micro] for f in feeds)
        same = left is not None and right is not None and left[1:3] == right[1:3]
        detail = {"same_event": same}
        for feed, sale in zip(feeds, (left, right)):
            detail[feed] = None if sale is None else dict(
                decision=sale[1], symbol=sale[2], exit=sale[3], net=str(sale[0]))
        pairs[f"{window}/{mode}/{micro}"] = detail
    successes = sum(Decimal(v) > 8 for v in full.values())
    return dict(passed=successes == 4, checked=len(grouped), sales=len(sales),
                above_eight=successes, full_matched_no_best=full,
                shared_events=sum(p["same_event"] for p in pairs.values()), pairs=pairs)
