import csv
from decimal import Decimal
from pathlib import Path


def selected(filename):
    with (Path(__file__).resolve().parents[3] / filename).open(
        encoding="utf-8-sig", newline=""
    ) as source:
        for row in csv.DictReader(source):
            if row["rule"] == "costs/impulse" and row["span"] == "all" and row["micro"] in ("0", "200"):
                yield row


accounts = list(selected("Accounts.csv"))
assert sorted(a["micro"] for a in accounts) == ["0", "200"]
sales = {"0": [], "200": []}
start = Decimal("8")
for row in selected("Sales.csv"):
    net = Decimal(row["credit"]) - Decimal(row["debit"])
    assert net == Decimal(row["net"])
    sales[row["micro"]].append((net, row["symbol"], row["exit"]))

for account in accounts:
    micro = account["micro"]
    ranked = sorted(sales[micro], key=lambda s: (-s[0], s[2], s[1]))
    cash = Decimal(account["cash"])
    assert len(ranked) == int(account["sales"])
    assert start + sum(r[0] for r in ranked) == cash
    assert ranked[0][0] == Decimal(account["best"])
    print("micro", micro, "sales", len(ranked), "cash", cash)
    for rank, (net, symbol, exit_time) in enumerate(ranked[:5], 1):
        print(rank, symbol, exit_time, net)
    first = None
    for n in range(1, len(ranked) + 1):
        kept = start + sum(r[0] for r in ranked[n:])
        assert kept == cash - sum(r[0] for r in ranked[:n])
        if n == 1:
            assert kept == Decimal(account["no_best"])
        if n <= 5:
            print("omit", n, "remaining", kept)
        if first is None and kept <= start:
            first = n
        if first is not None and n >= 5:
            break
    print("first nonpositive profit", first)
