"""Same-settlement-month omissions for archived, fixed-size purchases."""
from decimal import Decimal, localcontext


def _monthly(window, rows):
    start = {"full": 2025, "restart": 2026}[window]
    months = {f"{year}-{month:02d}": Decimal(0)
              for year in range(start, 2027) for month in range(1, 13)
              if (start, 8) <= (year, month) <= (2026, 11)}
    for row in rows:
        month = row["exit"][:7]
        if month not in months or not row["exit"].endswith("Z"):
            raise ValueError("sale outside UTC settlement calendar")
        net = Decimal(row["net"])
        if not net.is_finite() or net != Decimal(row["credit"]) - Decimal(row["debit"]):
            raise ValueError("unverified net settlement")
        months[month] += net
    return months


def _best(values):
    # Sorted order retains the earliest month of a strictly positive tie.
    return max((m for m in sorted(values) if values[m] > 0), key=values.get, default="")


def _compare(changed, daily):
    gap = {m: changed[m] - daily[m] for m in daily}
    diff = sum(gap.values())
    leader = (diff > 0) - (diff < 0)
    best_daily = _best(daily)
    best_leader = _best({m: leader * v for m, v in gap.items()})
    residuals = {m: diff - v for m, v in gap.items()}
    return dict(
        diff=str(diff),
        daily_best_month=best_daily, after_daily_best=str(residuals.get(best_daily, diff)),
        leader_best_month=best_leader, after_leader_best=str(residuals.get(best_leader, diff)),
        residuals={m: str(v) for m, v in residuals.items()},
        reversals=sum(leader * v < 0 for v in residuals.values()),
        ties=sum(v == 0 for v in residuals.values()),
    )


def analyze(cases):
    with localcontext() as ctx:
        ctx.prec = 64
        amounts = {key: _monthly(key[1], rows) for key, rows in cases.items()}
        results = {}
        for case, changed in amounts.items():
            rule, window, feed, micro = case
            if rule == "daily":
                continue
            control = ("daily", window, feed, micro)
            if control not in amounts:
                raise ValueError("missing corresponding daily account")
            results["|".join(case)] = _compare(changed, amounts[control])
        return results
