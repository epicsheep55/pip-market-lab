"""UTC month diagnostics on matched-source accounts. Dollar arithmetic is exact."""
from datetime import datetime
from decimal import Decimal as D, InvalidOperation
from itertools import product


FEEDS = ("kucoin", "binance")
MODES = ("continuation", "daily")
FEES = ("0", "200")
FULL = tuple(f"{y}-{m:02d}" for y in (2025, 2026) for m in range(1, 13)
             if (2025, 8) <= (y, m) <= (2026, 11))
MONTHS = {"full": FULL, "restart": FULL[-4:]}


def _key(row):
    return row["window"], row["micro"], row["signal"], row["mode"]


def _calculate(accounts, sales):
    keys = set(product(MONTHS, FEES, FEEDS, MODES))
    ledger = {}
    for row in accounts:
        if row["signal"] != row["execution"]:
            continue
        key = _key(row)
        if key in ledger or int(row["missing"]) or int(row["unresolved"]):
            raise ValueError("duplicate or incomplete account")
        ledger[key] = row
    if ledger.keys() != keys:
        raise ValueError("unexpected matched account coverage")

    amounts = {key: {} for key in keys}
    exits = {key: set() for key in keys}
    for row in sales:
        if row["signal"] != row["execution"]:
            continue
        key = _key(row)
        stamp = row["exit"]
        if not stamp.endswith("Z"):
            raise ValueError("non-UTC sale")
        when = datetime.fromisoformat(stamp)
        month = when.strftime("%Y-%m")
        if when in exits[key] or month not in MONTHS[key[0]]:
            raise ValueError("duplicate or out-of-window sale")
        exits[key].add(when)
        net = D(row["net"])
        if not net.is_finite() or net != D(row["credit"]) - D(row["debit"]):
            raise ValueError("sale net mismatch")
        amounts[key][month] = amounts[key].get(month, D(0)) + net

    for key, row in ledger.items():
        total = sum(amounts[key].values(), D(0))
        if (len(exits[key]) != int(row["sales"]) or total != D(row["cash"]) - 8
                or total != D(row["gross"]) - D(row["cost"])):
            raise ValueError("account reconciliation failed")

    results = {}
    checked = 0
    for window, micro in product(MONTHS, FEES):
        group = {(f, mode): (window, micro, f, mode) for f, mode in product(FEEDS, MODES)}
        missing = {f"{f}/{mode}": sorted(set(MONTHS[window]) - set(amounts[key]))
                   for (f, mode), key in group.items()}
        missing = {k: v for k, v in missing.items() if v}
        common = sorted(set.intersection(*(set(amounts[k]) for k in group.values())))
        counts = dict(both_positive=0, both_negative=0, opposite=0, ties=0)
        totals = dict.fromkeys(FEEDS, D(0))
        largest = None
        gap = D(-1)
        for month in common:
            a, b = (amounts[group[f, "continuation"]][month] - amounts[group[f, "daily"]][month]
                    for f in FEEDS)
            label = ("ties" if a == 0 or b == 0 else "both_positive" if min(a, b) > 0
                     else "both_negative" if max(a, b) < 0 else "opposite")
            counts[label] += 1
            totals["kucoin"] += a
            totals["binance"] += b
            if abs(a - b) > gap:
                gap = abs(a - b)
                largest = dict(month=month, kucoin=str(a), binance=str(b), abs_gap=str(gap))
        for f in FEEDS:
            c, d = (group[f, mode] for mode in MODES)
            def outside(key):
                return sum(v for month, v in amounts[key].items() if month not in common)
            if totals[f] + outside(c) - outside(d) != D(ledger[c]["cash"]) - D(ledger[d]["cash"]):
                raise ValueError("monthly margin mismatch")
        checked += len(common)
        results[f"{window}/{micro}"] = dict(
            common=len(common), **counts, missing=missing, largest=largest,
            common_net={k: str(v) for k, v in totals.items()})
    return dict(passed=True, checked=checked, accounts=len(ledger),
                matched_sales=sum(map(len, exits.values())), results=results)


def check(accounts, sales, reviews):
    try:
        return _calculate(accounts, sales)
    except (KeyError, ValueError, InvalidOperation, TypeError, AttributeError) as exc:
        return dict(passed=False, checked=0, error=str(exc))
