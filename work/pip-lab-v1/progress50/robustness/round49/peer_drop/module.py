"""Recompute window exclusions after removing positions open at the left edge."""
from collections import defaultdict
from decimal import Decimal as D, localcontext


MONTHS = tuple(f"{y:04d}-{m:02d}" for y in (2025, 2026) for m in range(1, 13)
               if (2025, 8) <= (y, m) <= (2026, 12))


def _money(value):
    return format(value, "f") if value else "0"


def _window(rows, start, end):
    kept, removed = [], []
    coins, months = defaultdict(D), defaultdict(D)
    for row in rows:
        month = row["exit"][:7]
        if not start <= month < end:
            continue
        amount = D(row["credit"]) - D(row["debit"])
        if not amount.is_finite() or amount != D(row["net"]):
            raise ValueError("After-cost amount mismatch")
        if row["entry"] > row["exit"] or not row["symbol"] or not row["entry"]:
            raise ValueError("Invalid trade")
        if row["entry"][:7] < start:
            removed.append(amount)
            continue
        kept.append((row["exit"], amount))
        coins[row["symbol"]] += amount
        months[month] += amount
    total = sum((amount for _, amount in kept), D(0))

    def remaining(items):
        # Sort by descending contribution then earliest date or alphabetical symbol.
        amount, _ = min(((-value, label) for label, value in items if value > 0),
                        default=(D(0), ""))
        return _money(total + amount)

    return {"n": len(kept), "net": _money(total), "less_sale": remaining(kept),
            "less_coin": remaining(coins.items()), "less_month": remaining(months.items()),
            "removed_n": len(removed), "removed_net": _money(sum(removed, D(0)))}


def analyze(cases):
    with localcontext() as context:
        context.prec = 60
        return {"|".join(key): {start: _window(rows, start, MONTHS[i + 4])
                                for i, start in enumerate(MONTHS[:-4])}
                for key, rows in cases.items()}
