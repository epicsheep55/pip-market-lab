"""Verify archived sizing outcomes and a one-tick SOL boundary. No scoring."""
import csv
import json
from collections import Counter
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 48
source = Path(__file__).resolve().parents[3] / "teams" / "quantity_hold"
rules = json.loads((source / "Rules.json").read_bytes())
cap, fee, floor = D(".62"), D("1.001"), D(".42")


def size(symbol, price):
    r = {k: D(v) for k, v in rules[symbol].items()}
    tick, step = r["tick"], r["step"]
    assert price % tick == 0
    units = (cap // (price * step * fee)) * step
    value = units * price
    assert value * fee <= cap < (units + step) * price * fee
    if value < floor:
        return units, "lot_floor"
    if units < r["minimum"]:
        return units, "base_min"
    assert units <= r["maximum"]
    stop = (price * D(".85") * D(".999") // tick) * tick
    for p in (price, stop):
        assert max(r["min_funds"], r["quote_min"]) <= units * p <= r["quote_max"]
    return units, "sale"


counts = Counter()
with (source / "Reviews.csv").open(encoding="ascii", newline="") as f:
    for row in csv.DictReader(f):
        if row["case"] != "all/10/lot" or not row["price"]:
            continue
        p = D(row["price"])
        u, reason = size(row["symbol"], p)
        assert D(row["cap"]) == cap and D(row["units"]) == u
        assert D(row["principal"]) == u * p and reason == row["disposition"]
        counts[reason] += 1
        if reason == "lot_floor":
            assert row["symbol"] == "SOL"
            print(row["stage"], p, u, u * p)
assert counts == {"base_min": 282, "lot_floor": 4, "sale": 266}
print(counts.total(), counts)

for p, u, reason in [("206.46", ".003", "sale"), ("206.47", ".002", "lot_floor"),
                     ("209.99", ".002", "lot_floor"), ("210.00", ".002", "sale")]:
    assert size("SOL", D(p)) == (D(u), reason)
    print(p, u, D(u) * D(p), "debit for .003 SOL", D(".003") * D(p) * fee)
