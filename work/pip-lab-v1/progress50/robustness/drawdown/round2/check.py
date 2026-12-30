"""Remove the largest recorded gains without altering any other sale."""
from csv import DictReader
from decimal import Decimal as D
from pathlib import Path

root = Path(__file__).resolve().parents[3]
start = D(8)


def selected(file):
    with (root / file).open(encoding="utf-8-sig", newline="") as data:
        for r in DictReader(data):
            if r["rule"] == "robustness/omit_jump" and r["span"] == "all" and r["micro"] in ("0", "200"):
                yield r


ledger = {"0": [], "200": []}
for row in selected("Sales.csv"):
    net = D(row["credit"]) - D(row["debit"])
    assert net == D(row["net"])
    ledger[row["micro"]].append((net, row["exit"], row["symbol"], D(row["settled"])))

for account in selected("Accounts.csv"):
    micro = account["micro"]
    sales = ledger.pop(micro)
    assert len(sales) == int(account["sales"])
    balance = start
    for gain, _, _, settled in sales:
        balance += gain
        assert balance == settled
    assert balance == D(account["cash"]) == start + D(account["total_net"])
    ranked = sorted(sales, key=lambda x: (-x[0], x[1], x[2]))
    assert ranked[0][0] == D(account["best"])
    print("micro", micro, "sales", len(sales), "cash", balance)
    first = None
    remains = balance
    for n, (gain, date, symbol, _) in enumerate(ranked, 1):
        remains -= gain
        if n == 1:
            assert remains == D(account["no_best"])
        if first is None and remains <= start:
            first = n
        if n <= 5 or n == first:
            assert remains == start + sum(s[0] for s in ranked[n:])
            print(n, date, symbol, gain, "remaining cash", remains)
        if n >= 5 and first is not None:
            break
    print("first count erasing profit", first)
assert not ledger
