"""Reconcile recorded sales to monthly totals and bound occupied hours."""
import csv
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product
from pathlib import Path

if sys.version_info[:2] != (3, 12) or not sys.dont_write_bytecode or not __debug__:
    raise SystemExit("Use Python 3.12 -B without optimization.")
root = Path(__file__).resolve().parents[3]
rules = ("original", "robustness/omit_jump", "costs/impulse")
cases = list(product(("all", "recent"), rules, ("0", "200")))
hour = timedelta(hours=1)


def read(path):
    selected = {case: [] for case in cases}
    with (root / path).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = row["span"], row["rule"], row["micro"]
            if key in selected:
                selected[key].append(row)
    return selected


def audit(sales, months):
    counts, earned = defaultdict(int), defaultdict(D)
    lower, stops, net = 0, 0, D(0)
    start = datetime.fromisoformat(months[0]["month"] + "-01T00:00Z")
    last = start
    for row in sales:
        enter, exit_at = map(datetime.fromisoformat, (row["entry"], row["exit"]))
        assert last <= enter <= exit_at and (exit_at - enter) % hour == timedelta()
        duration = (exit_at - enter) // hour
        stop = row["reason"] == "stop"
        assert duration < 24 if stop else row["reason"] == "time" and duration == 24
        lower += duration
        stops += stop
        last = exit_at + stop * hour
        month = row["exit"][:7]
        counts[month] += 1
        earned[month] += D(row["net"])
        net += D(row["net"])
        assert 8 + net == D(row["settled"])

    cursor, full, full_net = start, 0, D(0)
    for row in months:
        month = row["month"]
        assert row["account_resolved"] == "1" and month == cursor.strftime("%Y-%m")
        assert counts[month] == int(row["sales"]) and earned[month] == D(row["closed_net"])
        cursor += timedelta(days=int(row["days"]))
        if row["partial"] == "0":
            assert cursor.day == 1
            full += 1
            full_net += earned[month]
        else:
            assert row == months[-1] and int(row["days"]) == 27
    assert last <= cursor and sum(int(r["sales"]) for r in months) == len(sales)
    assert D(months[-1]["open_debit"]) == 0 and D(months[-1]["cash"]) == 8 + net
    days = (cursor - start).days
    hours = f"{lower}–{lower+stops}" if stops else str(lower)
    return (days, full, len(sales), hours), (net*100/days, full_net*100/full, net*100)


sales = read("Sales.csv")
months = read("evidence/calculator/AccountsMonthly.csv")
for span, rule in product(("all", "recent"), rules):
    base, added = [(span, rule, micro) for micro in ("0", "200")]
    stats, a = audit(sales[base], months[base])
    checked, b = audit(sales[added], months[added])
    assert stats == checked
    days, full, n, hours = stats
    pair = [f"{x:+.4f} / {y:+.4f}" for x, y in zip(a, b, strict=True)]
    print(f"| {span} {rule} | {days} | {full} | {n} | {n/days:.3f} | {hours} | "
          + " | ".join(pair) + " |")
print(f"{len(cases)} accounts checked, {sum(map(len, months.values()))} monthly records.")
