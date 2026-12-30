"""Check archived fee receipts without replaying any signals."""
import hashlib, json
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 50
folder = Path(__file__).resolve().parents[3] / "runs/brief29/margin"
summary = json.loads((folder / "Summary.json").read_bytes())
raw = (folder / "Lots.json").read_bytes()
assert hashlib.sha256(raw).hexdigest() == summary["log"]
cases = json.loads(raw)
assert cases.keys() == summary["costs"].keys() == set("0 100 130 140 200 310 3100 6200".split())
original = cases["0"]["active"]
units = {(r[1], r[2]): D(r[5]) for r in original}
sides = 2 * len(units)
gain = sum(D(r[10]) for r in original)
room = gain / sides
assert sides == 532 and room == D(summary["fixed_size_dollars_per_side"])
over = sum((D(".62") - D(r[8])) * sides < gain for r in original)
assert over == 70
print("fixed-history headroom", room, "purchases above 62c at that fee", over)
for key, scenario in cases.items():
    info, rows = summary["costs"][key], scenario["active"]
    fee = D(key) / 1000000
    cash = D(8)
    for r in rows:
        qty, buy, sell, debit, credit, net, settled = map(D, r[5:])
        assert qty * buy * D("1.001") + fee == debit <= min(cash / 10, D(".62"))
        assert qty * sell * D(".999") - fee == credit and credit - debit == net
        cash += net
        assert cash == settled
    lots = {(r[1], r[2]): D(r[5]) for r in rows}
    matched = units.keys() & lots.keys()
    assert len(lots) == len(rows) == info["sales"] and len(matched) == info["overlap"]
    assert sum(units[k] != lots[k] for k in matched) == info["changed"]
    assert 2 * fee * len(rows) == D(info["extra_paid"]) and cash == D(info["cash"])
    assert cash - max(D(r[10]) for r in rows) == D(info["less_best"]) < 8
    fixed = 8 + gain - sides * fee
    print(key, len(rows), len(matched), info["changed"], "fixed", fixed, "recorded", cash, "difference", cash - fixed)
