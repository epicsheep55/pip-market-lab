"""Reconcile recorded full-span results by token, without replaying trades."""
from collections import defaultdict
from csv import DictReader
from decimal import Decimal as D
from pathlib import Path


root = Path(__file__).resolve().parents[3]
settings = ("0", "200")


def records(name):
    with (root / name).open(encoding="utf-8-sig", newline="") as f:
        for row in DictReader(f):
            if (row["rule"] == "robustness/omit_jump" and row["span"] == "all"
                    and row["micro"] in settings):
                yield row


accounts = list(records("Accounts.csv"))
assert len(accounts) == len(settings)
groups = {m: defaultdict(lambda: [0, 0, D(0), D(0)]) for m in settings}
cash = {m: D(8) for m in settings}
for sale in records("Sales.csv"):
    m = sale["micro"]
    net = D(sale["credit"]) - D(sale["debit"])
    assert net == D(sale["net"])
    cash[m] += net
    assert cash[m] == D(sale["settled"])
    row = groups[m][sale["symbol"]]
    row[0] += 1
    row[1] += int(net > 0)
    row[2] += max(D(0), net)
    row[3] += min(D(0), net)

for m, tokens in groups.items():
    account, = (a for a in accounts if a["micro"] == m)
    net = {s: g + l for s, (_, _, g, l) in tokens.items()}
    best = max(sorted(tokens), key=net.get)
    count, wins, gains, losses = map(sum, zip(*tokens.values()))
    assert count == int(account["sales"]) and wins == int(account["positive"])
    assert len(tokens) == int(account["assets"])
    assert gains + losses == D(account["total_net"]) == sum(net.values())
    assert cash[m] == D(account["cash"]) == 8 + gains + losses
    assert net[best] == D(account["asset_gain"])
    remainder = 8 + sum(v for s, v in net.items() if s != best)
    assert remainder == D(account["no_asset"]) == cash[m] - net[best]
    print("micro", m, "token sales wins gains losses net")
    for s in sorted(tokens):
        print(s, *tokens[s], net[s])
    print("Total", count, wins, gains, losses, gains + losses)
    print("Cash", cash[m], "excluding", best, remainder)
