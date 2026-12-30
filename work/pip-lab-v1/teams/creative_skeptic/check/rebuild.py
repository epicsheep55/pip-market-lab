"""Independent PIP-272 ledger in cents and half-hours. Inputs from ../Plan.md."""
import csv
import hashlib
import sys
from pathlib import Path
from fractions import Fraction
from math import ceil

ROOT = Path(__file__).resolve().parent
assert sys.version_info[:2] == (3, 12)
LIMIT = 160
TARGET = 400_000
# Lifetime months, recurring half-hours, acquisition/onboarding half-hours, cash cents
CASES = {"Quick": (12, 4*1+1, 10+2, 5000), "Working": (6, 4*2+2, 18+6, 8000),
         "Slow": (4, 4*4+2, 32+8, 20000)}


def usd(cents):
    return f"{float(cents) / 100:.2f}"


def ledger(n, starts, price, case):
    _, service, setup, spend = case
    halfhours = 16 + service*n + setup*starts
    collections = 97*price*n
    costs = 16000 + 2000*n + spend*starts
    available = collections-costs
    return halfhours, collections, available, available-2000*halfhours


def steady(price, case):
    length = case[0]
    cycle = {}
    # Service hours alone rule out every n > 80 even before acquisition.
    for n in range(81):
        schedule = [n//length+(i < n%length) for i in range(length)]
        assert sum(schedule) == n
        rows = [ledger(n, count, price, case) for count in schedule]
        cycle[n] = tuple(zip(*rows))
    fit = [n for n, row in cycle.items() if sum(row[0]) <= length*LIMIT]
    always = [n for n, row in cycle.items() if max(row[0]) <= LIMIT]
    best = max(fit, key=lambda n: sum(cycle[n][3]))
    avg = lambda n, j: Fraction(sum(cycle[n][j]), length)
    margin = avg(1, 3)-avg(0, 3)
    required = ceil((TARGET-avg(0, 3))/margin) if margin > 0 else None
    if required is not None:
        assert avg(required-1, 3) < TARGET <= avg(required, 3)
    every = [n for n in always if min(cycle[n][3]) >= TARGET]
    return dict(average_cap=max(fit), best_n=best, best_cash=usd(avg(best, 2)),
                best_profit=usd(avg(best, 3)), required_n=required or "none",
                peak_hours_at_average_cap=max(cycle[max(fit)][0])/2,
                constant_cap=max(always), every_month_n=min(every) if every else "none")


def ramp(price, case):
    length = case[0]
    starts = []
    total_cash = total_profit = delayed_cash = previous = 0
    for month in range(1, 17):
        ongoing = sum(start > month-length for start in starts)
        buy = int(ledger(ongoing+1, 1, price, case)[0] <= LIMIT)
        if buy:
            starts.append(month)
        n = ongoing+buy
        units, billed, cash, profit = ledger(n, buy, price, case)
        assert units <= LIMIT and n == min(month, length)
        total_cash += cash
        total_profit += profit
        delayed_cash += cash - billed + previous
        previous = billed
        assert delayed_cash + billed == total_cash
        yield dict(month=month, active=n, new=buy, hours=units/2, cash=usd(cash),
                   profit=usd(profit), cash_to_date=usd(total_cash), profit_to_date=usd(total_profit),
                   delayed_cash_to_date=usd(delayed_cash), net_pending=usd(billed),
                   target_met=int(profit >= TARGET))


def save(name, rows):
    with (ROOT / name).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    summary, monthly = [], []
    for label, case in CASES.items():
        for price in (500, 750, 1000):
            key = dict(case=label, price=price)
            path = list(ramp(price, case))
            monthly.extend(key | row for row in path)
            year = path[11]
            later = path[-1]
            assert all(row["profit"] == later["profit"] for row in path[12:])
            summary.append(key | steady(price, case) | dict(
                first_cash=path[0]["cash"], first_profit=path[0]["profit"],
                first_delayed_cash=path[0]["delayed_cash_to_date"],
                year_cash=year["cash_to_date"], year_profit=year["profit_to_date"],
                year_target_months=sum(row["target_met"] for row in path[:12]),
                year_delayed_cash=year["delayed_cash_to_date"], year_net_pending=year["net_pending"],
                later_cash_per_month=later["cash"], later_profit_per_month=later["profit"],
                later_target_months=sum(row["target_met"] for row in path[12:])))
    assert len(summary) == 9 and len(monthly) == 144
    save("summary.csv", summary)
    save("monthly.csv", monthly)
    files = ["../Plan.md", "Scope.md", "rebuild.py", "summary.csv", "monthly.csv"]
    receipts = [f"{hashlib.sha256((ROOT / f).read_bytes()).hexdigest()}  {f}" for f in files]
    (ROOT / "sha256.txt").write_text("\n".join(receipts)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
