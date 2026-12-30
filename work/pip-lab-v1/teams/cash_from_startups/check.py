"""PIP-300. Offline only. No projected payout dates."""
import csv
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import sys


BASE = Path(__file__).resolve().parent


def pressure(blocked):
    liquid = 40000 - blocked
    gaps = [4000 * m + blocked for m in (12, 16)]
    return dict(blocked=blocked, liquid=liquid, first_gain=4000, gaps_12_16=gaps,
                required_net_pct_1_12_16=[f"{D(100)*x/liquid:.2f}" for x in (4000, *gaps)],
                full_bills_and_remainder_if_spending_principal=list(divmod(liquid, 4000)),
                private_value=None if blocked else 0, verified_monthly_income_credit=0)


def pension():
    with (BASE / "Pension.csv").open(encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f))
    ids = {(r["partnership"], r["first_funding"]) for r in rows}
    if len(ids) != 3 or len(rows) != 12:
        raise ValueError("Incomplete pension sample")
    for year in (2007, 2009, 2012, 2017):
        date = f"{year}-09-30"
        group = [r for r in rows if r["flow_date"] == date]
        if len(group) != 3 or {(r["partnership"], r["first_funding"]) for r in group} != ids:
            raise ValueError("Missing or duplicate fund. Withhold comparison.")
        amounts = [(int(r["distributed_value_USD"]), int(r["drawn_USD"]), r["partnership"])
                   for r in group]
        total, cost = (sum(v[i] for v in amounts) for i in (0, 1))
        top, paid, name = max(amounts)
        yield dict(cutoff=date, drawn=cost, distributed_value=total, above_drawn=total-cost,
                   multiple=f"{D(total)/cost:.6f}", largest_distribution=name,
                   without_largest_distribution=f"{D(total-top)/cost:.6f}",
                   without_largest_fund=f"{D(total-top)/(cost-paid):.6f}",
                   cash_only=None, remaining_value=None)


def result():
    # British Business Bank 2025, Tables A.3–A.4. Same pooled denominator.
    uk = {"2012-13": (157, 213), "2016-17": (46, 181),
          "2018-19": (15, 148), "2020-21": (8, 131)}
    cost = 5000000 + 5000000 + 750000
    sale = 22790000
    files = ("Plan.md", "Matched.md", "Followup.md", "Pension.csv", "check.py")
    return dict(pressure_USD=[pressure(x) for x in (0, 4000, 10000)],
                SERS_USD=list(pension()),
                UK_per_100_pooled={k: dict(distributed=d, total=t, approximate_residual=t-d)
                                   for k, (d, t) in uk.items()},
                Augmentum_GBP=dict(cost=cost, sale=sale, gross_gain=sale-cost,
                                   multiple=str(D(sale)/cost), sale_credit_day=None),
                sha256={name: sha256((BASE/name).read_bytes()).hexdigest() for name in files})


if __name__ == "__main__":
    output = json.dumps(result(), indent=2) + "\n"
    if sys.argv[1:] == ["--verify"]:
        if (BASE / "Result.json").read_text(encoding="utf8") != output:
            raise SystemExit("Results or source hashes differ")
        print("PIP-300 arithmetic and local hashes agree.")
    else:
        print(output, end="")
