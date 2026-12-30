"""Reconcile frozen sale records only. Run with Python 3.12 -B."""

import csv
import hashlib
import json
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path


root = Path(__file__).resolve().parents[3]
rules = ("original", "robustness/omit_jump", "costs/impulse")
spans = ("all", "recent")
receipt = json.loads((root / "Screen.json").read_text(encoding="utf-8"))
for name, field in (("Accounts.csv", "accounts"), ("Sales.csv", "trades")):
    with (root / name).open("rb") as data:
        assert hashlib.file_digest(data, "sha256").hexdigest() == receipt[field]


def records(name):
    with (root / name).open(encoding="utf-8", newline="") as data:
        for row in csv.DictReader(data):
            if row["micro"] == "200" and row["rule"] in rules and row["span"] in spans:
                yield (row["span"], row["rule"]), row


accounts = list(records("Accounts.csv"))
assert len(accounts) == len(dict(accounts)) == 6
accounts = dict(accounts)
symbols = defaultdict(lambda: defaultdict(D))
groups = defaultdict(lambda: [0, D(0), D(0)])
balances = defaultdict(lambda: D(8))
for key, row in records("Sales.csv"):
    symbol = row["symbol"]
    net = D(row["credit"]) - D(row["debit"])
    assert net == D(row["net"])
    balances[key] += net
    assert balances[key] == D(row["settled"])
    symbols[key][symbol] += net
    for group in ("total", "ZEC" if symbol == "ZEC" else "others"):
        values = groups[key, group]
        values[0] += 1
        values[1] += D(row["gross"])
        values[2] += net

for key, account in accounts.items():
    count, gross, net = groups[key, "total"]
    assert int(account["missing"]) == int(account["unresolved"]) == 0
    assert count == int(account["sales"])
    assert gross == D(account["gross"]) and gross - net == D(account["cost"])
    assert net == D(account["total_net"]) and 8 + net == D(account["cash"])
    assert 8 + net - max(symbols[key].values()) == D(account["no_asset"])
    if key[0] == "all":
        assert max(symbols[key], key=symbols[key].get) == "ZEC"
    else:
        assert max(symbols[key], key=symbols[key].get) != "ZEC"
    n_other, _, non_zec = groups[key, "others"]
    assert non_zec == net - symbols[key]["ZEC"]
    print(*key, f"without ZEC: {n_other}/{count} sales, cash {8+non_zec:.12f}")

for span in spans:
    for rule in rules[1:]:
        control, candidate = (span, "original"), (span, rule)
        gain = D(accounts[candidate]["cash"]) - D(accounts[control]["cash"])
        subtotal = D(0)
        for group in ("ZEC", "others"):
            n0, g0, p0 = groups[control, group]
            n1, g1, p1 = groups[candidate, group]
            higher_gross = g1 - g0
            cost_relief = (g0 - p0) - (g1 - p1)
            improvement = higher_gross + cost_relief
            assert improvement == p1 - p0 > 0
            subtotal += improvement
            print(span, rule, group, f"{n1} vs {n0} sales",
                  f"gross {higher_gross:+.12f}, costs saved {cost_relief:+.12f},",
                  f"net {improvement:.12f}/{gain:.12f} = {100*improvement/gain:.2f}%")
        assert subtotal == gain
        assert (groups[candidate, "others"][2] > 0) == (span == "recent")
print(f"Reconciled {sum(int(a['sales']) for a in accounts.values())} sales in {len(accounts)} records")
