"""Synthetic boundary tests. --verify consumes the lead's fixed source and paths."""
from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
lib = runpy.run_path(str(HERE / "module.py"))


def sale(day, end, name, amount):
    return dict(decision=day + "T00:00Z", entry=day + "T01:00Z", exit=end + "T00:00Z",
                symbol=name, net=amount, debit=".5", credit=str(D(".5") + D(amount)),
                settled="999")


control = [sale("2025-09-01", "2025-09-02", "X", ".2"),
           sale("2025-11-30", "2025-12-01", "X", "-.1"),
           sale("2025-12-02", "2025-12-03", "X", ".3"),
           sale("2026-03-31", "2026-04-01", "Y", ".04"),
           sale("2026-04-02", "2026-04-03", "Z", "-.04"),
           sale("2026-07-31", "2026-08-01", "Y", ".12")]
path = dict(control=control, skip=[control[i] for i in (0, 1, 3, 4)],
            blocked={"B": "X", "C": "Y", "D": ""})
prior = lib["_summarize"](control)
prior["B"]["inherited_net"] = "-.1"
report = lib["_pair"](control, path, prior)
skip = report["skip"]
assert D(skip["B"]["settled_open"]) == D("8.2")
assert D(skip["B"]["training_carry_net"]) == D("-.1")
assert D(skip["B"]["net"]) == D("-.1") and skip["B"]["sales"] == 1
assert skip["C"]["sales"] == 2 and D(skip["C"]["net"]) == 0 and skip["C"]["empty_months"] == 3
assert skip["D"]["sales"] == 0 and skip["D"]["empty_months"] == 4
assert D(skip["T"]["settled_close"]) == D("8.1") and D(report["control"]["T"]["settled_close"]) == D("8.52")
assert skip["T"]["positive_months"] == 0 and skip["T"]["empty_months"] == 10
assert D(skip["T"]["training_carry_net"]) == D("-.1")
for fault in ("omitted carry", "incorrect net", "wrong prior", "wrong ending", "wrong carry"):
    original, changed, anchor = deepcopy((control, path, prior))
    if fault == "omitted carry":
        del changed["skip"][1]
    elif fault == "incorrect net":
        original[2]["net"] = "0"
    elif fault == "wrong prior":
        anchor["A"]["settled_open"] = "7"
    elif fault == "wrong ending":
        anchor["D"]["settled_close"] = "9"
    else:
        anchor["B"]["inherited_net"] = "0"
    try:
        lib["_pair"](original, changed, anchor)
    except ValueError:
        pass
    else:
        raise AssertionError(fault)
print("Training, two crossing purchases, active zero month, empty block and five corruptions passed")

if "--verify" in sys.argv:
    lead = runpy.run_path(str(HERE.parent / "forward.py"))
    cases, previous = lead["archive"]()
    reports = lib["analyze"](cases, lead["prepare"](cases, previous))
    for label in ("control", "skip"):
        totals = [v[label]["T"] for v in reports.values()]
        empty = [(k, b) for k, v in reports.items() for b in "BCD" if not v[label][b]["sales"]]
        print(label, len(reports), "histories. Sales, positive months, empty months",
              *(sum(r[k] for r in totals) for k in ("sales", "positive_months", "empty_months")),
              "empty blocks", empty)
    print("Training purchases held at B", sum(r["entry"] < lib["B_START"] <= r["exit"]
                                              for rows in cases.values() for r in rows))
