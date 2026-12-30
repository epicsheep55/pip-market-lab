"""Independent omission of each UTC settlement month, without replacing sales."""
from datetime import datetime
from decimal import Decimal


def _account(window, sales):
    year = {"full": 2025, "restart": 2026}[window]
    months = [f"{y}-{m:02}" for y in range(year, 2027) for m in range(1, 13)
              if (year, 8) <= (y, m) <= (2026, 11)]
    ledger = []
    for sale in sales:
        month = datetime.strptime(sale["exit"], "%Y-%m-%dT%H:00Z").strftime("%Y-%m")
        net = Decimal(sale["credit"]) - Decimal(sale["debit"])
        if month not in months or not net.is_finite() or net != Decimal(sale["net"]):
            raise ValueError("invalid settlement date or amount")
        ledger.append((month, net))
    original = sum((v for _, v in ledger), Decimal(0))
    # Directly re-sum surviving transactions each time, including empty omissions.
    residuals = {month: sum((v for m, v in ledger if m != month), Decimal(0))
                 for month in months}
    smallest = min(residuals, key=residuals.get)
    return dict(residuals={m: format(v, "f") for m, v in residuals.items()},
                positive=sum(v > 0 for v in residuals.values()),
                zero=sum(v == 0 for v in residuals.values()),
                negative=sum(v < 0 for v in residuals.values()),
                weakest_month=smallest if residuals[smallest] < original else "")


def analyze(cases):
    return {"|".join(key): _account(key[1], rows) for key, rows in sorted(cases.items())}
