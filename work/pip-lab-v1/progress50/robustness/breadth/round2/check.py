"""Check recorded net dollars per dollar debited for the four specified accounts."""
import csv
import json
from decimal import Decimal as D
from pathlib import Path

root = Path(__file__).resolve().parents[3]
groups = {(r, m): {} for r in ("robustness/omit_jump", "costs/impulse") for m in ("0", "200")}


def rows(name):
    with (root / name).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = row["rule"], row["micro"]
            if row["span"] == "all" and key in groups:
                yield key, row


def rates(tokens):
    debit = sum(d for _, d, _ in tokens)
    net = sum(n for _, _, n in tokens)
    equal = sum(n / d for _, d, n in tokens) / len(tokens)
    return f"pooled {net/debit:+.5%}  equal {equal:+.5%}"


screen = json.loads((root / "Screen.json").read_text(encoding="utf-8"))["checks"]
accounts = dict(rows("Accounts.csv"))
for key, sale in rows("Sales.csv"):
    debit, net = D(sale["debit"]), D(sale["net"])
    assert debit > 0 and D(sale["credit"]) - debit == net
    token = sale["symbol"]
    count, paid, earned = groups[key].get(token, (0, D(0), D(0)))
    groups[key][token] = count + 1, paid + debit, earned + net

for key, tokens in groups.items():
    a = accounts[key]
    checks = screen[key[0]]["conditions"][key[1]]
    assert checks["complete"] and a["unresolved"] == a["missing"] == "0"
    assert len(tokens) == int(a["assets"])
    assert sum(t[0] for t in tokens.values()) == int(a["sales"])
    assert sum(t[2] for t in tokens.values()) == D(a["total_net"])
    top = max(tokens, key=lambda s: tokens[s][2])
    assert tokens[top][2] == D(a["asset_gain"])
    assert D(a["cash"]) - tokens[top][2] == D(a["no_asset"])
    assert checks["no_asset"] == (D(a["no_asset"]) > 8)
    other = [t for s, t in tokens.items() if s != top]
    print(*key, rates(tokens.values()), "without", top, rates(other))
    for symbol, (count, debit, net) in sorted(tokens.items()):
        print(symbol, count, debit, net, f"{net/debit:+.5%}", "thin" if count < 10 else "")
