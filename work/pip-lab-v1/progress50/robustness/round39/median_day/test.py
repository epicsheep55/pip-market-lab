"""Synthetic checks only. Use --ledger for the separate archived comparison."""
from decimal import Decimal as D
from pathlib import Path
import csv
import json
import runpy
import sys

lib = runpy.run_path(str(Path(__file__).with_name("module.py")))
compare = lib["_compare"]


def sale(d, symbol, units, net, settled, reason="time"):
    return dict(decision=d, symbol=symbol, entry=d + "e", exit=d + "x", units=units,
                debit="0.6", credit=str(D("0.6") + D(net)), net=net, settled=settled, reason=reason)


def reviews(statuses):
    return {k: dict(symbol=k, status=s) for k, s in zip("ABC", statuses, strict=True)}


mr = reviews(("bought", "bought", "busy"))
cr = reviews(("bought", "open", "bought"))
ms = {"A": sale("A", "A", "1.00", ".1", "8.1"), "B": sale("B", "B", "2", "-.1", "8")}
cs = {"A": sale("A", "A", ".8", ".15", "8.15", "stop"), "C": sale("C", "C", "5", ".1", "8.25")}
r = compare(mr, cr, ms, cs)
assert (r["shared"], r["matched_only"], r["crossed_only"]) == (1, 1, 1)
assert (r["changed_exit"], r["changed_exit_hour"], r["changed_reason"]) == (1, 0, 1)
assert r["changed_units"] == 1 and D(r["unit_delta_by_coin"]["A"]) == D("-.2")
assert r["transitions"] == {"bought->open": 1, "busy->bought": 1}
assert D(r["crossed_minus_matched_net"]) == D(".25")
assert compare(mr, mr, ms, ms)["changed_units"] == 0
different_entry = dict(ms, A=dict(ms["A"], entry="other hour"))
assert compare(mr, mr, ms, different_entry)["shared"] == 1
for bad_reviews, bad_sales in ((dict(cr, A=dict(cr["A"], symbol="Z")), cs),
                               (cr, {"A": cs["A"]}),
                               (cr, dict(cs, C=dict(cs["C"], settled="8.24")))):
    try:
        compare(mr, bad_reviews, ms, bad_sales)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted an inconsistent ledger")
print("Synthetic transitions, matching, size, cash and 3 damaged ledgers passed")

if "--ledger" in sys.argv:
    with (lib["SOURCE"] / "Sales.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["window"] == "restart"
                and r["mode"] == "daily" and r["signal"] == r["execution"]]
    report = lib["analyze"](rows)
    assert sum(r["reviews"] for r in report.values()) == 1952
    assert all(r["shared"] == 35 and not (r["changed_exit"] or r["changed_status"])
               for r in report.values())
    print(json.dumps(report, indent=2))
