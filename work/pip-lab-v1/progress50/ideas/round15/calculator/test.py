"""Boundary and accounting tests on synthetic bars only."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from calculate import D, H, gate, path, v, limits

rule = v.Rule(*map(D, (".01", "100", ".01", ".01", ".1", "100", ".1", ".01")))
ticket = gate(D(1), rule, D(0))
assert ticket["ok"] and ticket["buy"] == D("1.01") and ticket["units"] == D(".61")
assert ticket["debit"] == D(".6167161") and ticket["stress"] == D(".85")
fee = D(".0002")
charged = gate(D(1), rule, fee)
assert charged["debit"] - ticket["debit"] == fee
reject = gate(D(100), rule, D(0))
assert not reject["ok"] and "base_min" in reject["failed"] and "lot_floor" in reject["failed"]
assert "base_step" in limits(rule, D(2), D(".015"))
start = v.epoch("2025-01-01")
key = dict(period="example", micro=0, symbol="TEST")


def bar(o="1", low=".95", close="1"):
    return v.Bar(*map(D, (o, "2", low, close)))


def calc(bars, mode="stop", prior=ticket, actual=ticket, fixed=D(0)):
    book = {start+i*H: x for i, x in enumerate(bars) if x is not None}
    return path(key, mode, prior, actual, book, start, start+2*H, rule, fixed)


for first, second in ((reject, ticket), (ticket, reject)):
    result, ref = calc([], prior=first, actual=second)
    assert result["status"] == "unavailable" and result["cash"] == result["debit"] == ""
    assert ref is None and result["missing_marks"] == 0
hit, ref = calc([bar(low=".8585")])
assert hit["reason"] == "stop" and hit["hours"] == 0 and ref == D(".8585")
gap, ref = calc([bar(), bar(".7", ".65")])
assert gap["hours"] == 1 and gap["sell"] == D(".69") and ref == D(".7")
final, ref = calc([bar(), bar(), bar("1.2", ".5")])
assert final["hours"] == 2 and final["reason"] == "time" and ref == D("1.2")
hold, ref = calc([bar(low=".1"), bar(), bar("1.2")], "hold", charged, charged, fee)
assert hold["reason"] == "time" and hold["sell"] == D("1.19")
assert hold["cash"] == final["cash"] - 2*fee == D(8) + D("1.19")*D(".61")*D(".999") - fee - charged["debit"]
for source, missing in (([bar(), None, bar()], 1), ([bar(), bar()], 0),
                        ([bar(".1", ".09", ".1"), bar(), bar()], 1),
                        ([bar(), bar(), bar(".1", ".09", ".1")], 0)):
    row, ref = calc(source, "hold")
    assert row["status"] == "unresolved" and row["missing_marks"] == missing
    assert row["debit"] == ticket["debit"] and row["cash"] == row["credit"] == "" and ref is None
print("PASS: tick/lot, fee, rejection, two gates, stop equality, gap, final open, hold and four unresolved controls")
