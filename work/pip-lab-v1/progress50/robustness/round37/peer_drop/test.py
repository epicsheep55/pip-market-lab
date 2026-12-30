"""Synthetic events only. Run with Python 3.12 -B -I -S."""
import json
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path

analyze = run_path(str(Path(__file__).with_name("module.py")))["analyze"]


def event(decision, symbol, units, close, opening, exits):
    marks = {h: dict(raw_exit=p, gross=str((D(p) - D(opening)) * D(units)))
             for h, p in zip((1, 4, 12, 24), exits, strict=True)}
    return dict(decision=decision, symbol=symbol, units=units, c1=close, o1=opening, marks=marks)


def run(rows):
    tree = analyze({("full", "kucoin", "0"): rows})
    return json.loads(json.dumps(tree))["full|kucoin|0"]


def rejected(rows):
    try:
        run(rows)
    except (KeyError, ValueError, ZeroDivisionError):
        return
    raise AssertionError("Accepted bad input")


a = event("a", "ZEC", ".005", "100", "110", ("99", "121", "110", "110"))
b = event("b", "BTC", ".03", "20", "18", ("19.8", "18", "15.3", "15.3"))
c = event("c", "SOL", ".01", "40", "42", ("44.1", "42", "42", "42"))
two = run([a, b])
both = two["all"]
assert D(both["delay"]) == D("-.01") and D(both["mean_pct"]) == D(both["median_pct"]) == 0
first = both["marks"]["1"]
assert D(first["gross"]) == D("-.001") and D(first["mean_pct"]) == D(first["median_pct"]) == 0
assert D(two["zec"]["marks"]["1"]["mean_pct"]) == -10 and D(two["other"]["marks"]["1"]["mean_pct"]) == 10
assert both["marks"]["12"] == both["marks"]["24"] and D(both["marks"]["12"]["gross"]) == D("-.081")
three = run([a, b, c])
assert D(three["all"]["median_pct"]) == D(three["all"]["marks"]["1"]["median_pct"]) == 5
assert all(m["n"] == expected for label, expected in [("all", 3), ("zec", 1), ("other", 2)]
           for m in three[label]["marks"].values())
assert all(D(three["all"]["marks"][h]["gross"]) == sum(D(three[g]["marks"][h]["gross"])
           for g in ("zec", "other")) for h in ("1", "4", "12", "24"))
empty = run([a])["other"]
assert empty["n"] == 0 and empty["mean_pct"] is None and empty["marks"]["4"]["median_pct"] is None
rejected([a, a])
rejected([dict(a, c1="0")])
rejected([dict(a, o1="0")])
rejected([dict(a, units="0")])
rejected([dict(a, marks={})])
rejected([dict(a, marks={**a["marks"], 1: dict(a["marks"][1], gross="9")})])
print("8 summary checks and 6 rejection checks passed")
