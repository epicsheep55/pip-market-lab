"""Synthetic displacement chains only. Python 3.12 -B -I -S."""
import json
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path

module = run_path(str(Path(__file__).with_name("module.py")))
compare = module["_compare"]


def hour(h):
    return (datetime(2026, 8, 1) + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00Z")


def sale(d, lag, cents, end=None):
    return dict(decision=hour(d), entry=hour(d+lag), exit=hour(end if end is not None else d+lag+24),
                reason="stop" if end is not None else "time", symbol="ETH", debit=".50",
                credit=str(D(".50") + D(cents)/100), net=str(D(cents)/100))


def path(statuses, sales, halt=""):
    reviews = [dict(decision=hour(i*6), symbol="ETH", status=s) for i, s in enumerate(statuses.split())]
    cash = None if halt else str(8 + sum(D(s["net"]) for s in sales))
    return dict(reviews=reviews, sales=sales, halt=halt, cash=cash, account=dict(cash=cash))


one = path("bought busy busy busy busy bought busy", [sale(0, 1, -3), sale(30, 1, 5)])
odd = path("open bought busy busy busy busy bought", [sale(6, 2, 6), sale(36, 1, -1)])
legs = {1: one, 2: dict(sales=[sale(6, 2, 6), sale(30, 2, 3)])}
key = ("full", "kucoin", "0")
out = json.loads(json.dumps(module["analyze"]({key: legs}, {key+("odd",): odd, key+("even",): one})))
result = out["full|kucoin|0|odd"]
assert (result["shared"], result["lost"], result["added"], result["busy_changed"]) == (0, 2, 2, 3)
assert D(result["lost_delta"]) == D("-.02") and D(result["added_delta"]) == D(".05")
assert D(result["total_delta"]) == D(".03") and result["causes"] == {"open": 4}
assert result["absent_both"] == result["lost_also_bought_delayed"] == 1
assert result["changes"][-1]["root"] == hour(0) and result["changes"][-1]["blocker"] == hour(30)
assert out["full|kucoin|0|even"]["total_delta"] == "0"
stopped = path("bought bought busy", [sale(0, 1, -5, 5), sale(6, 1, 2)])
later = path("bought busy bought", [sale(0, 2, -10, 6), sale(12, 2, -1)])
legs = {1: stopped, 2: later}
change = compare(legs, later)
assert D(change["shared_delta"]) == D("-.05") and D(change["total_delta"]) == D("-.08")
assert change["causes"] == {"stop_timing": 2} and change["changes"][0]["blocker"] == hour(0)
prefix = compare(legs, path("bought", later["sales"][:1], hour(6)))
assert prefix["prefix_only"] and prefix["compared_reviews"] == 1 and prefix["lost"] == 0
assert D(prefix["total_delta"]) == D("-.05")
for bad in [dict(later, cash="8"), dict(later, reviews=later["reviews"][:2]),
            dict(later, sales=[sale(0, 2, -10, 5), later["sales"][1]])]:
    try:
        compare(legs, bad)
    except ValueError:
        continue
    raise AssertionError("Inconsistent path accepted")
print("10 comparison checks and 3 rejection checks passed")
