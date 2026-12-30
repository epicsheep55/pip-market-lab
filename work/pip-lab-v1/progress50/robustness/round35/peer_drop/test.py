"""Synthetic inputs only. Run with Python 3.12 -B -I -S."""
import json
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path

analyze = run_path(str(Path(__file__).with_name("module.py")))["analyze"]


def sale(decision, symbol, debit, nets):
    marks = {hour: dict(net=net, gross=str(D(net) + D(".002")), credit=str(D(net) + D(debit)))
             for hour, net in zip((1, 4, 12, 24), nets, strict=True)}
    return dict(decision=decision, symbol=symbol, debit=debit, marks=marks, **marks[24])


def compute(rows):
    output = analyze({("full", "kucoin", "0"): rows})
    return json.loads(json.dumps(output))["full|kucoin|0"]


def rejected(rows):
    try:
        compute(rows)
    except (KeyError, ValueError):
        return
    raise AssertionError("Malformed data admitted")


a = sale("A", "ZEC", ".50", (".05", ".02", ".00", "-.01"))
b = sale("B", "ETH", ".60", ("-.06", ".03", ".00", "-.02"))
c = sale("C", "BTC", ".45", (".00", ".045", ".045", ".045"))
pair = compute([a, b])
one = pair["1"]["all"]
assert D(one["mean_pct"]) == D(one["median_pct"]) == 0 and D(one["net"]) == D("-.01")
assert D(one["mean"]) == D(one["median"]) == D("-.005") and D(one["gross"]) == D("-.006")
assert all([entry[s]["n"] for s in ("all", "zec", "other")] == [2, 1, 1] for entry in pair.values())
assert [entry["all"]["wins"] for entry in pair.values()] == [1, 2, 0, 0]
three = compute([a, b, c])
assert D(three["4"]["all"]["median_pct"]) == 5 and D(three["4"]["all"]["median"]) == D(".03")
assert D(three["12"]["other"]["mean_pct"]) == 5 and three["12"]["other"]["wins"] == 1
empty = dict(n=0, wins=0, net="0", gross="0", mean=None, median=None, mean_pct=None, median_pct=None)
assert compute([])["24"]["all"] == compute([a])["1"]["other"] == compute([b])["4"]["zec"] == empty
rejected([a, a])
rejected([dict(a, symbol="")])
rejected([dict(a, marks={h: m for h, m in a["marks"].items() if h != 12})])
rejected([dict(a, debit="0")])
rejected([dict(a, gross="9")])
rejected([dict(a, marks={**a["marks"], 1: dict(a["marks"][1], credit="1.00")})])
print("7 summary checks and 6 rejection checks passed")
