"""PIP-272. Exact arithmetic on invented cases. No requests or external dependencies."""

from dataclasses import dataclass
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
from math import ceil, floor
from pathlib import Path
import csv
import sys

HERE = Path(__file__).resolve().parent
assert sys.version_info[:2] == (3, 12)
ADMIN, LIMIT, WAGE, FIXED, ACTIVE_COST = 8, 80, 40, 160, 20
KEEP, TARGET, REVIEWS = F(97, 100), 4_000, 4
PRICES = 500, 750, 1_000


@dataclass(frozen=True)
class Terms:
    name: str
    hours_check: F
    support: F
    sales: int
    setup: int
    upfront: int
    life: int

    @property
    def service(self):
        return REVIEWS * self.hours_check + self.support

    @property
    def start(self):
        return self.sales + self.setup


CASES = (Terms("Quick", F(1, 2), F(1, 2), 5, 1, 50, 12),
         Terms("Working", F(1), F(1), 9, 3, 80, 6),
         Terms("Slow", F(2), F(1), 16, 4, 200, 4))


def ledger(c, price, n, starts, uncollected=0):
    hours = ADMIN + n * c.service + starts * c.start
    cash = KEEP * price * (n - uncollected) - FIXED - ACTIVE_COST * n - starts * c.upfront
    return hours, cash, cash - hours * WAGE


def launch(c, p):
    starts, rows = [], []
    cash_total = profit_total = 0
    for m in range(1, 17):
        retained = sum(t > m - c.life for t in starts)
        first = ledger(c, p, retained + 1, 1)[0] <= LIMIT
        if first:
            starts.append(m)
        n = retained + int(first)
        hr, cash, profit = ledger(c, p, n, int(first))
        cash_total += cash
        profit_total += profit
        assert hr <= LIMIT
        rows.append(dict(case=c.name, price=p, month=m, new=int(first), active=n,
                         checks=REVIEWS * n, hours=hr, revenue=n * p, cash=cash,
                         economic_profit=profit, cash_to_date=cash_total,
                         economic_to_date=profit_total, effective_hourly_cash=cash/hr))
    return rows


def cycle(c, p, n):
    """Choose the most evenly staggered possible whole-contract starts."""
    counts = [floor(F(i+1, c.life)*n)-floor(F(i, c.life)*n) for i in range(c.life)]
    assert sum(counts) == n and max(counts) == ceil(F(n, c.life))
    rows = [ledger(c, p, n, new) for new in counts]
    hr, cash, econ = ledger(c, p, n, F(n, c.life))
    assert [sum(col)/c.life for col in zip(*rows)] == [hr, cash, econ]
    peak = max(row[0] for row in rows)
    weak = min(row[2] for row in rows)
    need_mean = F(TARGET-econ, n)/KEEP+p if n else None
    need_all = F(TARGET-weak, n)/KEEP+p if n else None
    return dict(case=c.name, price=p, active=n, starts_by_month=" ".join(map(str, counts)),
                mean_hours=hr, peak_hours=peak, monthly_fits=peak <= LIMIT, mean_cash=cash,
                mean_economic=econ, worst_economic=weak, months_at_target=sum(r[2] >= TARGET for r in rows),
                months_in_cycle=c.life, worst_economic_one_unpaid=weak-p*KEEP if n else None,
                min_price_mean_ceiling_cents=F(ceil(100*need_mean), 100) if n else None,
                min_price_all_ceiling_cents=F(ceil(100*need_all), 100) if n else None)


def summary(c, p, records, path):
    def first_count(seq, field):
        return next((row["active"] for row in seq if row[field] >= TARGET), "none")
    month_fits = [r for r in records if r["monthly_fits"]]
    mean_fits = [r for r in records if r["mean_hours"] <= LIMIT]
    hr, cash, econ = ledger(c, p, 1, F(1, c.life))
    added_econ = econ + FIXED + ADMIN*WAGE
    need = ceil((TARGET + FIXED + ADMIN*WAGE) / added_econ) if added_econ > 0 else "none"
    peak_fit = month_fits[-1]
    out = dict(case=c.name, price=p, per_check=p/F(REVIEWS), buyer_hours_for_labor_only=p/F(50*REVIEWS),
               average_capacity=mean_fits[-1]["active"], min_for_mean_ignoring_capacity=need,
               best_averaged_economic=max(r["mean_economic"] for r in mean_fits),
               calendar_capacity=peak_fit["active"], calendar_best_economic=max(r["mean_economic"] for r in month_fits),
               calendar_at_capacity_cash=peak_fit["mean_cash"], calendar_at_capacity_economic=peak_fit["mean_economic"],
               calendar_min_for_mean=first_count(month_fits, "mean_economic"),
               calendar_min_for_every_month=first_count(month_fits, "worst_economic"),
               setup_month_if_paid_late=ledger(c, p, 1, 1, 1)[1], month1_cash=path[0]["cash"],
               month1_economic=path[0]["economic_profit"], year1_cash=path[11]["cash_to_date"],
               year1_economic=path[11]["economic_to_date"], year1_avg_economic=path[11]["economic_to_date"]/12,
               year1_target_months=sum(r["economic_profit"] >= TARGET for r in path[:12]),
               year1_negative_months=sum(r["economic_profit"] < 0 for r in path[:12]),
               year1_worst_economic=min(r["economic_profit"] for r in path[:12]),
               months13_16_mean_cash=sum(r["cash"] for r in path[12:])/4,
               months13_16_mean_economic=sum(r["economic_profit"] for r in path[12:])/4,
               month16_active=path[-1]["active"], month16_hours=path[-1]["hours"],
               total16_cash=path[-1]["cash_to_date"], total16_economic=path[-1]["economic_to_date"])
    return out


def save(filename, rows):
    with (HERE / filename).open("w", newline="", encoding="utf-8") as stream:
        w = csv.DictWriter(stream, list(rows[0]), lineterminator="\n")
        w.writeheader()
        for row in rows:
            w.writerow({k: f"{float(v):.2f}" if isinstance(v, F) else v for k, v in row.items()})


if __name__ == "__main__":
    totals, months, schedules = [], [], []
    for case, price in product(CASES, PRICES):
        path = launch(case, price)
        cap = floor((LIMIT-ADMIN) / (case.service + F(case.start, case.life)))
        cases = [cycle(case, price, n) for n in range(cap+2)]
        totals.append(summary(case, price, cases, path))
        months.extend(path)
        schedules.extend(cases)
    save("Summary.csv", totals)
    save("Monthly.csv", months)
    save("Schedule.csv", schedules)
    names = ("Plan.md", "Timing.md", "stress.py", "Summary.csv", "Monthly.csv", "Schedule.csv")
    (HERE / "Receipt.txt").write_text("".join(
        f"{sha256((HERE / f).read_bytes()).hexdigest()}  {f}\n" for f in names), encoding="utf-8", newline="\n")
