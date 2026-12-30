"""Compare the largest net sales in the released full-span accounts."""
import csv
import hashlib
import json
from decimal import Decimal as D
from pathlib import Path


root = Path(__file__).resolve().parents[3]
screen = json.loads((root / "Screen.json").read_text(encoding="utf-8"))
rules = ("robustness/omit_jump", "costs/impulse")
rates = ("0", "200")
records = {(rule, rate): {} for rule in rules for rate in rates}


def rows(name, field):
    path = root / name
    with path.open("rb") as source:
        assert hashlib.file_digest(source, "sha256").hexdigest() == screen[field]
    with path.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            key = row["rule"], row["micro"]
            if row["span"] == "all" and key in records:
                yield key, row


accounts = dict(rows("Accounts.csv", "accounts"))
for key, row in rows("Sales.csv", "trades"):
    sale = row["symbol"], row["entry"], row["exit"]
    assert sale not in records[key]
    recomputed = D(row["credit"]) - D(row["debit"])
    assert recomputed == D(row["net"])
    records[key][sale] = recomputed

for rate in rates:
    tops = []
    for rule in rules:
        data, account = records[rule, rate], accounts[rule, rate]
        order = sorted(data, key=data.get, reverse=True)
        assert len(order) == int(account["sales"])
        assert data[order[0]] == D(account["best"])
        assert all(data[order[n - 1]] > data[order[n]] for n in (1, 2, 3, 5))
        tops.append(order[:5])
    a, b = tops
    print("micro", rate, "overlap", {n: len(set(a[:n]) & set(b[:n])) for n in (1, 2, 3, 5)})
    for sale in a:
        if sale in b:
            left, right = (records[rule, rate][sale] for rule in rules)
            assert left == right
            print(a.index(sale) + 1, b.index(sale) + 1, *sale, left, right)
