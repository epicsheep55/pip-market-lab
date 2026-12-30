import csv
import json
from decimal import Decimal as D
from pathlib import Path

root = Path(__file__).resolve().parents[3]
rule = "costs/impulse"
settings = ("0", "200")
tokens = "BNB BTC ETH SOL TAO XRP ZEC".split()


def selected(name):
    with (root / name).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["rule"] == rule and row["span"] == "all" and row["micro"] in settings:
                yield row["micro"], row


accounts = list(selected("Accounts.csv"))
assert sorted(m for m, _ in accounts) == list(settings)
checks = json.loads((root / "Screen.json").read_text(encoding="utf-8"))["checks"][rule]
stats = {m: {t: [0, 0, D(0), D(0)] for t in tokens} for m in settings}
cash = dict.fromkeys(settings, D(8))
for m, row in selected("Sales.csv"):
    net = D(row["credit"]) - D(row["debit"])
    assert net == D(row["net"])
    cash[m] += net
    assert cash[m] == D(row["settled"])
    s = stats[m][row["symbol"]]
    s[0] += 1
    s[1] += net > 0
    s[2] += max(net, 0)
    s[3] += min(net, 0)

print("micro token sales wins gains losses net")
for m, a in accounts:
    totals = {}
    for token, (count, wins, gain, loss) in stats[m].items():
        print(m, token, count, wins, f"{gain:.12f}", f"{loss:.12f}", f"{gain+loss:.12f}")
        if count:
            totals[token] = gain + loss
    count, wins, gain, loss = map(sum, zip(*stats[m].values()))
    winner = max(totals, key=totals.get)
    remainder = D(8) + sum(net for t, net in totals.items() if t != winner)
    assert (count, wins, len(totals)) == tuple(int(a[k]) for k in ("sales", "positive", "assets"))
    assert gain + loss == D(a["total_net"]) == cash[m] - 8
    assert cash[m] == D(a["cash"])
    assert totals[winner] == D(a["asset_gain"]) and remainder == D(a["no_asset"])
    assert checks["conditions"][m]["no_asset"] == (remainder > 8)
    print(m, "total", count, wins, gain, loss, gain + loss)
    print("cash", cash[m], "excluding", winner, remainder)
