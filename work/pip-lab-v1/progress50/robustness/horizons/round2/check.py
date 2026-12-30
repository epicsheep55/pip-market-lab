"""Measure the influence of the largest winning sales on four fixed ledgers."""
import csv
import hashlib
import json
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path

root = Path(__file__).resolve().parents[3]
screen = json.loads((root / "Screen.json").read_text(encoding="utf-8"))
keys = [(rule, micro) for rule in ("robustness/omit_jump", "costs/impulse")
        for micro in ("0", "200")]


def selected(filename, receipt):
    path = root / filename
    with path.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == screen[receipt]
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["rule"], row["micro"]
            if key in keys and row["span"] == "all":
                yield key, row


accounts = list(selected("Accounts.csv", "accounts"))
assert sorted(k for k, _ in accounts) == sorted(keys)
groups = {k: defaultdict(list) for k in keys}
for key, row in selected("Sales.csv", "trades"):
    assert D(row["net"]) == D(row["credit"]) - D(row["debit"])
    groups[key][row["symbol"]].append(D(row["net"]))

print("rule micro coin wins minimum one_fewer enough")
for key in keys:
    account = dict(accounts)[key]
    sales = groups[key]
    assert sum(map(len, sales.values())) == int(account["sales"])
    totals = {coin: sum(values) for coin, values in sales.items()}
    assert D(8) + sum(totals.values()) == D(account["cash"])
    coin = max(sorted(totals), key=totals.get)
    assert totals[coin] == D(account["asset_gain"])
    others = D(8) + sum(value for name, value in totals.items() if name != coin)
    assert others == D(account["no_asset"])
    base = others + sum(value for value in sales[coin] if value <= 0)
    wins = sorted((value for value in sales[coin] if value > 0), reverse=True)
    assert base <= 8 < base + sum(wins)
    k = next(i for i in range(1, len(wins) + 1) if base + sum(wins[:i]) > 8)
    fewer = D(account["cash"]) - sum(wins[k-1:])
    enough = D(account["cash"]) - sum(wins[k:])
    assert fewer <= 8 < enough and enough - fewer == wins[k-1]
    print(*key, coin, len(wins), k, fewer, enough)
