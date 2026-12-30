"""Synthetic panels only. Exercise missing purchases, signed votes and tie order."""
import json
import runpy
from decimal import Decimal as D
from pathlib import Path

lib = runpy.run_path(str(Path(__file__).with_name("module.py")))
rules, panels, analyze = (lib[k] for k in ("RULES", "PANELS", "analyze"))
cases = {(r, "full", *p): [] for r in rules for p in panels}


def sale(day, amount, h=1, symbol="ZEC"):
    return dict(symbol=symbol, entry=f"2026-08-{day:02}T{h:02}:00Z",
                exit=f"2026-08-{day:02}T{h + 1:02}:00Z",
                debit=".5", credit=str(D(".5") + D(amount)), net=amount)


empty = analyze(cases)["global"]
assert empty["date"] == empty["broadest"] == empty["median"] == ""
for i, panel in enumerate(panels):
    for j, rule in enumerate(rules):
        rows = cases[rule, "full", *panel]
        rows.append(sale(1, ".3", symbol="BTC"))
        if j < 4:
            rows.append(sale(2, ".3"))
        if j == 4:
            rows.extend([sale(2, ".1"), sale(2, "-.2", 7)])
        if j < 4 or j == 5 + i:
            rows.append(sale(3, ".4"))
cases["daily", "restart", *panels[0]] = [sale(4, ".4")]
partial = analyze(cases)
for p in panels:
    assert partial["|".join(p)]["date"] == "2026-08-03"
common = partial["global"]
assert common["date"] == "" and common["ranking"] == []
assert common["broadest"] == "2026-08-02" and common["broadest_winning_rules"] == 4
assert D(common["broadest_median"]) == 0

for i, panel in enumerate(panels):
    for j, rule in enumerate(rules):
        rows = cases[rule, "full", *panel]
        if j < 5:
            rows.append(sale(4, ".20"))
        if j < 6:
            rows.extend([sale(5, ".20"), sale(6, ".20")])
        rows.append(sale(7, ".01"))
        if j < 8:
            rows.append(sale(8, ".30" if i != 3 else "-.01"))
report = json.loads(json.dumps(analyze(cases)))
g = report["global"]
assert [d["date"] for d in g["ranking"]] == [f"2026-08-0{i}" for i in (5, 6, 4, 7)]
assert g["winning_rules"] == 6 and D(g["median"]) == D(".2")
assert g["broadest"] == "2026-08-07" and g["broadest_winning_rules"] == 9
assert all(d["date"] != "2026-08-08" for d in g["ranking"])
assert report["kucoin|0"]["date"] == "2026-08-03"

for bad in ("missing", "net", "exit"):
    altered = dict(cases)
    key = ("daily", "full", *panels[0])
    if bad == "missing":
        del altered[key]
    else:
        altered[key] = [dict(sale(1, ".2"), **{bad: "0" if bad == "net" else ""})]
    try:
        analyze(altered)
    except ValueError:
        pass
    else:
        raise AssertionError(bad)
print("Passed empty, partial, qualifying and three damaged synthetic inputs")
