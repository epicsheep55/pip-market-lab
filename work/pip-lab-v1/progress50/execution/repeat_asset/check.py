"""Attribute prior paper sales only. Zeroing an asset leaves every other lot unchanged."""
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import json

folder = Path(__file__).resolve().parents[3] / "runs/brief29/margin"
summary = json.loads((folder / "Summary.json").read_bytes())
data = (folder / "Lots.json").read_bytes()
assert sha256(data).hexdigest() == summary["log"]
logs = json.loads(data)
assert logs.keys() == summary["costs"].keys() and len(logs) == 8
for fee, log in logs.items():
    rows = log["active"]
    saved = summary["costs"][fee]
    counts, nets = Counter(), Counter()
    cash, last = D(8), ""
    for decision, asset, entry, exit_at, why, units, buy, sale, debit, credit, net, settled in rows:
        assert last < decision < entry <= exit_at and why in ("time", "stop")
        assert D(credit) - D(debit) == D(net)
        cash += D(net)
        assert cash == D(settled)
        counts[asset] += 1
        nets[asset] += D(net)
        last = exit_at
    assert len(rows) == saved["sales"] and cash == D(saved["cash"]) == 8 + sum(nets.values())
    top = max(nets, key=nets.get)
    rest = 8 + sum(D(r[10]) for r in rows if r[1] != top)
    assert rest == cash - nets[top] < 8
    assert top == ("BNB" if fee == "6200" else "ZEC")
    repeats = sum(a[1] == b[1] for a, b in zip(rows, rows[1:]))
    print(fee, len(rows), len(counts), repeats, cash, top, counts[top], nets[top], rest)
    if fee == "0":
        assert (len(rows), len(counts), repeats, counts[top]) == (266, 6, 82, 92)
        assert rest == D("7.389769235374")
        print(sorted(counts.items()), sorted(nets.items()))
        print("Evenly weighted asset equivalent", len(rows)**2 / sum(n*n for n in counts.values()))
    if fee == "200":
        assert rest == D("7.320310992304")
assert [r[:5] for r in logs["0"]["active"]] == [r[:5] for r in logs["200"]["active"]]
