"""Reconcile the two supplied records. Run Python 3.12 -B check.py."""
import calendar
import csv
import hashlib
import io
import sys
from decimal import Decimal as D
from itertools import product
from pathlib import Path

assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
here = Path(__file__).resolve().parent
root = here.parents[2]
keys = list(product(("original", "robustness/omit_jump", "costs/impulse"), ("all", "recent"), ("0", "200")))


def load(name, digest):
    path = root / name
    groups = {key: [] for key in keys}
    with path.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == digest
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["rule"], row["span"], row["micro"]
            if key in groups:
                groups[key].append(row)
    return groups


def reconcile(key, trades, rows):
    rule, span, micro = key
    months = [f"2025-{n:02}" for n in range(8, 13)] + [f"2026-{n:02}" for n in range(1, 13)]
    if span == "recent":
        months = months[12:]
    assert [r["month"] for r in rows] == months
    last = ""
    settled = D(8)
    for t in trades:
        assert last < t["decision"] < t["entry"] <= t["exit"] <= "2026-12-27T23:00Z"
        assert t["decision"][:7] >= months[0]
        assert D(t["credit"]) - D(t["debit"]) == D(t["net"])
        settled += D(t["net"])
        assert settled == D(t["settled"])
        last = t["exit"]

    cash = D(8)
    gains = []
    for r in rows:
        m = r["month"]
        partial = m == "2026-12"
        assert int(r["partial"]) == partial and r["account_resolved"] == "1"
        assert int(r["days"]) == (27 if partial else calendar.monthrange(int(m[:4]), int(m[5:]))[1])
        closed = [t for t in trades if t["exit"][:7] == m]
        paid = sum(D(t["debit"]) for t in trades if t["entry"][:7] == m)
        received = sum(D(t["credit"]) for t in closed)
        held = sum(D(t["debit"]) for t in trades if t["entry"][:7] <= m < t["exit"][:7])
        gains.append(received - sum(D(t["debit"]) for t in closed))
        cash += received - paid
        assert cash + held == 8 + sum(gains)
        assert (len(closed), gains[-1], paid, received, held, cash, cash + held) == tuple(
            D(r[k]) for k in ("sales", "closed_net", "paid", "received", "open_debit", "cash", "start_plus_closed_net"))
    assert cash == settled and held == 0
    full = gains[:-1]
    groups = [("months_1_12", full[:12]), ("months_13_16", full[12:])] if span == "all" else [("restart_1_4", full)]
    for label, values in groups + [("dec_1_27", gains[-1:])]:
        yield [rule, span, micro, label, len(values), sum(v > 0 for v in values),
               sum(v < 0 for v in values), sum(v == 0 for v in values), sum(values)]


sales = load("Sales.csv", "bda06cb56280fd46806e7b739d1c1b045bacd7dd592e0bc4a2ec140e929a6925")
monthly = load("evidence/calculator/AccountsMonthly.csv", "7d685ab9bf7f92ac010d3bbf3f8bb597902e051a9db413bf9c5e22c1256495cd")
data = io.StringIO()
writer = csv.writer(data, lineterminator="\n")
writer.writerow("rule span micro segment periods positive losing flat closed_net_usd".split())
for key in keys:
    writer.writerows(reconcile(key, sales[key], monthly[key]))
output = here / "Segments.csv"
if sys.argv[1:] == ["--save"]:
    with output.open("xb") as f:
        f.write(data.getvalue().encode("ascii"))
assert output.read_bytes() == data.getvalue().encode("ascii")
print("Month-end records", sum(map(len, monthly.values())), "with open debit",
      sum(D(r["open_debit"]) > 0 for records in monthly.values() for r in records),
      "sale rows across overlapping cases", sum(map(len, sales.values())))
