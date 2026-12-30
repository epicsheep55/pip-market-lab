"""Check whether a 7-cent upfront expense changes recorded purchase caps."""
import json
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path

root = Path(__file__).resolve().parents[3] / "runs/brief29/margin"
summary = json.loads((root / "Summary.json").read_bytes())
raw = (root / "Lots.json").read_bytes()
assert sha256(raw).hexdigest() == summary["log"]
lots = json.loads(raw)
assert set(lots) == set(summary["costs"]) == set("0 100 130 140 200 310 3100 6200".split())
fee = D(".07")
for key, case in summary["costs"].items():
    rows = lots[key]["active"]
    cash = D(8)
    lowest = cash
    assert len(rows) == case["sales"]
    assert D(case["extra_paid"]) == D(key) * 2 * len(rows) / 1_000_000
    for row in rows:
        debit, credit, net, after = map(D, row[-4:])
        assert credit - debit == net and cash + net == after
        cash = after
        lowest = min(lowest, cash)
    assert cash == D(case["cash"])
    same_cap = lowest - fee >= D("6.20")
    assert same_cap == (key != "6200")
    print(key, "minimum settled", lowest, "gain", cash - 8,
          "after 7 cents", cash - fee if same_cap else "withheld")
    if key == "0":
        assert cash - D(".06") > 8 > cash - fee
        assert cash - 8 == D(".069510273074")
        assert cash - max(D(r[-2]) for r in rows) == D(case["less_best"]) < 8
    if key == "200":
        assert cash < 8 and cash - fee == D("7.893423574304")
