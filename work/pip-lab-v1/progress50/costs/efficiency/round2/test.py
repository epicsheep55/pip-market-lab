"""Audit already recorded purchases and sales. No prices or strategy code loaded."""
import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal as D, getcontext
from itertools import product
from pathlib import Path

getcontext().prec = 50
root = Path(__file__).resolve().parents[3]
screen = json.loads((root / "Screen.json").read_text(encoding="utf-8-sig"))
for filename, digest in [("Accounts.csv", "accounts"), ("Sales.csv", "trades")]:
    with (root / filename).open("rb") as source:
        assert hashlib.file_digest(source, "sha256").hexdigest() == screen[digest]

rules = ("original", "robustness/omit_jump", "costs/impulse")
keys = tuple(product(rules, ("all", "recent"), (0, 200, 310, 3100)))


def rows(filename):
    with (root / filename).open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            if row["rule"] in rules:
                key = (row["rule"], row["span"], int(row["micro"]))
                assert key in keys, key
                yield key, row


summary = {k: Counter() for k in keys}
fee = D("0.001")
for key, row in rows("Sales.csv"):
    totals = summary[key]
    units, buy, sell, debit, credit, net, gross, settled = (
        D(row[name]) for name in "units buy sell debit credit net gross settled".split()
    )
    assert min(units, buy, sell) > 0
    purchase, sale = units * buy, units * sell
    fixed = D(key[2]) / 1_000_000
    paid_buy = debit - purchase - fixed
    paid_sell = sale - credit - fixed
    where = key, row["entry"], row["symbol"]
    assert paid_buy == fee * purchase, (where, "buy fee", paid_buy)
    assert paid_sell == fee * sale, (where, "sell fee", paid_sell)
    price_effect = gross - (sale - purchase)
    assert price_effect >= 0, (where, "price effect")
    assert net == credit - debit, (where, "net")
    assert net == gross - price_effect - paid_buy - paid_sell - 2 * fixed, where
    totals.update(sales=1, gross=gross, price_effect=price_effect, buy_fee=paid_buy,
                  sell_fee=paid_sell, fixed=2 * fixed, net=net)
    assert settled == D(8) + totals["net"], (where, "settled")

verified = set()
for key, account in rows("Accounts.csv"):
    assert key not in verified
    totals = summary[key]
    totals["percent"] = totals["buy_fee"] + totals["sell_fee"]
    totals["cost"] = totals["price_effect"] + totals["percent"] + totals["fixed"]
    assert totals["sales"] == int(account["sales"]) > 0, key
    assert int(account["missing"]) == int(account["unresolved"]) == 0, key
    assert totals["gross"] == D(account["gross"]), key
    assert totals["cost"] == D(account["cost"]), key
    assert totals["net"] == D(account["total_net"]) == D(account["cash"]) - 8, key
    verified.add(key)
assert verified == set(keys)

print("rule span micro sales gross price_effect percent fixed cost net")
for key in keys:
    print(*key, *(summary[key][field] for field in
                 "sales gross price_effect percent fixed cost net".split()))
count = sum(t["sales"] for t in summary.values())
print(len(verified), "accounts,", count, "sale rows,", 2 * count, "leg fee checks passed")
