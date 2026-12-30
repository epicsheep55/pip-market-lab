"""Compare already completed independent ledgers with the lead's CSV files."""
import csv
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from rebuild import CASES, LIMIT, ROOT, TARGET, ledger


def indexed(path, *extra):
    result = {}
    with path.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            key = tuple(row[name] for name in ("case", "price", *extra))
            assert key not in result
            result[key] = row
    return result


def compare(a, b, fields):
    assert a.keys() == b.keys()
    for k in a:
        for our, their in fields.items():
            l, r = a[k][our], b[k][their]
            assert l == r or Decimal(l) == Decimal(r), (k, our, l, r)
    return len(a)


def crosscheck():
    parent = ROOT.parent
    m = compare(indexed(ROOT/"monthly.csv", "month"), indexed(parent/"Monthly.csv", "month"),
                dict(active="active", new="new", hours="hours", cash="cash", profit="economic_profit",
                     cash_to_date="cash_to_date", profit_to_date="economic_to_date"))
    s = compare(indexed(ROOT/"summary.csv"), indexed(parent/"Summary.csv"),
                dict(average_cap="average_capacity", best_profit="best_averaged_economic",
                     required_n="min_for_mean_ignoring_capacity", constant_cap="calendar_capacity",
                     every_month_n="calendar_min_for_every_month", first_cash="month1_cash",
                     first_profit="month1_economic", first_delayed_cash="setup_month_if_paid_late",
                     year_cash="year1_cash", year_profit="year1_economic",
                     year_target_months="year1_target_months", later_cash_per_month="months13_16_mean_cash",
                     later_profit_per_month="months13_16_mean_economic"))
    assert m == 144 and s == 9
    schedule = indexed(parent/"Schedule.csv", "active")
    for (name, price, count), row in schedule.items():
        case = CASES[name]
        duration = case[0]
        p, n = int(price), int(count)
        starts = list(map(int, row["starts_by_month"].split()))
        assert len(starts) == duration and sum(starts) == n and max(starts)-min(starts) <= 1
        hours, _, cash, econ = zip(*(ledger(n, x, p, case) for x in starts))
        assert str(max(hours) <= LIMIT) == row["monthly_fits"]
        assert Decimal(row["peak_hours"])*2 == max(hours)
        assert Decimal(row["worst_economic"])*100 == min(econ)
        assert int(row["months_at_target"]) == sum(v >= TARGET for v in econ)
        for key, values, factor in (("mean_hours", hours, 2), ("mean_cash", cash, 100),
                                    ("mean_economic", econ, 100)):
            exact = Decimal(sum(values))/(duration*factor)
            assert abs(exact-Decimal(row[key])) <= Decimal("0.005")
        if n:
            assert Decimal(row["worst_economic_one_unpaid"])*100 == min(econ)-p*97
            # Verify both the sufficiency of the quoted price and failure one cent lower.
            for key, op in (("min_price_mean_ceiling_cents", sum), ("min_price_all_ceiling_cents", min)):
                hurdle = TARGET*(duration if op is sum else 1)
                quoted = Decimal(row[key])
                test = lambda x: op(v + (x-p)*n*97 for v in econ)
                assert test(quoted-Decimal("0.01")) < hurdle <= test(quoted), (name, p, n, key)
    print(f"Matched {s} summary rows, {m} monthly rows, {len(schedule)} schedule rows.")
    for folder, name in ((ROOT, "sha256.txt"), (parent, "Receipt.txt")):
        for line in (folder/name).read_text(encoding="utf-8").splitlines():
            digest, file = line.split(maxsplit=1)
            assert sha256((folder/file).read_bytes()).hexdigest() == digest
    print("Both input and results receipts matched.")


if __name__ == "__main__":
    crosscheck()
