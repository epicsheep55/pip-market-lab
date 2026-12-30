"""Synthetic bars only. Exercise the original 0 fixed-cost sale logic."""
import json, sys
from decimal import Decimal as D
from pathlib import Path

assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
source = Path(__file__).resolve().parents[3] / "teams" / "quantity_hold"
sys.path.insert(0, str(source))
import replay as r

rules = json.loads((source / "Rules.json").read_bytes())["SOL"]
rule = r.Rule(**{k: D(v) for k, v in rules.items()})
q, debit, threshold = D(".006"), D(".60120060"), D("85.085")
h = r.H
flat = r.Bar(*([D(100)] * 4))

def probe(opening, low, expected):
    bars = {-h: flat, h: flat, 3*h: flat}
    if opening:
        bars[2*h] = r.Bar(D(opening), D(opening), D(low), D(low))
    result, _, effects = r.run({"SOL": bars}, {}, {"SOL": rule}, 0, 36*h, 10,
                               "lot", original={0: "SOL", 6*h: ""})
    if expected in ("missing_hold", "sale_min_funds"):
        p = result["pending"]
        assert result["unresolved"] == 2*h and p["reason"] == expected
        assert (p["units"], p["debit"], p["retained_cash"]) == (q, debit, 8-debit)
        assert not result["sales"] and result["money"]["credit"] == 0
        assert result["cash"] is result["net"] is None and result["reviews"] == 1
        print(opening, expected, "no credit, terminal balance withheld")
        return
    credit = q * D(expected) * D(".999")
    trade, = result["sales"]
    assert effects[0][1] == min(D(opening), threshold)
    assert trade[3:10] == [2*h, "stop", q, D("100.10"), D(expected), debit, credit]
    assert result["cash"] == 8 - debit + credit
    print(opening, expected, "credit", credit, "net", credit-debit,
          "loss on debit", f"{1-credit/debit:.2%}")

probe("100", "85.08", "84.99")
probe("70", "70", "69.93")
probe("16.69", "16.69", "16.67")
probe("16.68", "16.68", "sale_min_funds")
probe(None, None, "missing_hold")
