import csv
import hashlib
import json
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path

root = Path(__file__).resolve().parents[3]
screen = json.loads((root / "Screen.json").read_text(encoding="utf-8"))
ledgers = {(rule, micro): [] for rule in ("robustness/omit_jump", "costs/impulse")
           for micro in ("0", "200")}


def selected(file, seal):
    with (root / file).open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == screen[seal]
    with (root / file).open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key = row["rule"], row["micro"]
            if row["span"] == "all" and key in ledgers:
                yield key, row


accounts = {}
for key, row in selected("Accounts.csv", "accounts"):
    assert key not in accounts
    accounts[key] = row
for key, row in selected("Sales.csv", "trades"):
    net = D(row["credit"]) - D(row["debit"])
    assert net == D(row["net"])
    ledgers[key].append((row["symbol"], net, D(row["settled"])))

print("rule micro count cash top net without need share gains losses needWins winShare")
for (rule, micro), rows in ledgers.items():
    a = accounts[rule, micro]
    assert len(rows) == int(a["sales"]) and a["missing"] == a["unresolved"] == "0"
    cash, by_symbol = D(8), defaultdict(D)
    for symbol, net, settled in rows:
        cash += net
        assert cash == settled
        by_symbol[symbol] += net
    assert cash == D(a["cash"]) == 8 + D(a["total_net"])
    top = max(by_symbol, key=by_symbol.get)
    total = by_symbol[top]
    wins = sum(net for s, net, _ in rows if s == top and net > 0)
    losses = sum(-net for s, net, _ in rows if s == top and net < 0)
    without = 8 + sum(net for s, net, _ in rows if s != top)
    assert wins - losses == total == D(a["asset_gain"])
    assert cash - total == without == D(a["no_asset"]) < 8
    assert screen["checks"][rule]["conditions"][micro]["no_asset"] is False
    need = 8 - without
    need_wins = need + losses
    assert without + need == cash - wins + need_wins == 8
    print(rule, micro, len(rows), cash, top, total, without, need, f"{need/total:.6%}",
          wins, losses, need_wins, f"{need_wins/wins:.6%}")
