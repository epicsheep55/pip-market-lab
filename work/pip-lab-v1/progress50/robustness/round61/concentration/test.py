import json
import runpy
from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path


api = runpy.run_path(str(Path(__file__).with_name("module.py")))


def clock(i, extra=0):
    dt = datetime(2026, 8, 1) + timedelta(hours=6*i+extra)
    return dt.strftime("%Y-%m-%dT%H:00Z")


def ledger(events):
    cash = D(8)
    reviews, sales = [], []
    for i, (symbol, status, *amount) in enumerate(events):
        reviews.append(dict(decision=clock(i), symbol=symbol, status=status))
        if status == "bought":
            gain = D(amount[0])
            cash += gain
            sales.append(dict(decision=clock(i), symbol=symbol, entry=clock(i,1), exit=clock(i+1),
                              reason="stop", units=".5", debit=".6", credit=str(D(".6")+gain),
                              net=str(gain), settled=str(cash)))
    return dict(sales=sales, reviews=reviews, cash=str(cash))


k = ledger([("X","bought",".10"), ("Y","busy"), ("Z","bought","-.08"), ("V","busy"),
            ("A","bought",".03"), ("","blank"), ("S","bought",".05"), ("","blank"),
            ("M","bought",".01"), ("","blank"), ("R","bought",".02")])
b = ledger([("","blank"), ("Y","bought",".04"), ("Z","busy"), ("W","bought",".03"),
            ("","blank"), ("","blank"), ("S","bought",".04"), ("","blank"),
            ("N","bought","-.02"), ("","blank"), ("R","close")])
cases = {(w,s,e,m): k if s == "kucoin" else b
         for w,e,m in api["GROUPS"] for s in api["FEEDS"]}
out = json.loads(json.dumps(api["analyze"](cases)))
assert len(out) == 8
r = out["restart|binance|200"]
assert (r["shared"], r["k_only"], r["b_only"]) == (1,5,3)
assert (D(r["shared_delta"]), D(r["k_only_net"]), D(r["b_only_net"]), D(r["delta"])) == (
    D(".01"), D(".08"), D(".05"), D(".04"))
assert r["k_only_status"] == dict(blank=2, busy=1, bought=1, close=1)
assert r["b_only_status"] == dict(busy=2, bought=1)
assert len(r["details"]) == 8 and D(r["shared_changes"][0]["delta"]) == D(".01")
events = {v["symbol"]:v for v in r["details"]}
assert events["Y"]["blocker_exit"] == clock(1)
assert events["Z"]["depth"] == 2 and events["Z"]["root"] == clock(0)
assert events["Z"]["root_symbol"] == "X" and events["Z"]["root_cause"] == "nomination"
assert events["W"]["cause"] == "nomination" and events["W"]["blocker_symbol"] == "Z"
assert events["A"]["other_status"] == "blank" and events["A"]["blocker_symbol"] == "W"
assert events["M"]["other_pick"] == "N" and events["R"]["root_cause"] == "close"
assert "details" not in out["full|kucoin|0"]

same = api["compare"](k, k, True)
assert same["shared"] == 6 and same["details"] == [] and same["delta"] == "0"
empty = ledger([("","blank")])
assert api["compare"](empty, empty, True)["shared"] == 0
early = ledger([("X","bought",".01"), ("Y","bought",".02")])
early["sales"][0]["exit"] = clock(0,5)
late = ledger([("X","bought",".01"), ("Y","busy")])
event = api["compare"](early, late, True)["details"][0]
assert event["root_cause"] == "shared_exit_difference" and event["depth"] == 1

faults = ("busy", "calendar", "repeat", "net", "cash", "symbol", "missing_sale")
for fault in faults:
    bad = deepcopy(k)
    if fault == "busy":
        bad["reviews"][1]["status"] = "late"
    if fault == "calendar":
        bad["reviews"].pop(5)
    if fault == "repeat":
        bad["sales"].append(bad["sales"][0])
    if fault == "net":
        bad["sales"][0]["net"] = "0"
    if fault == "cash":
        bad["cash"] = "8"
    if fault == "symbol":
        bad["sales"][0]["symbol"] = "Q"
    if fault == "missing_sale":
        bad["sales"].pop()
    try:
        api["compare"](bad, b, True)
    except ValueError:
        continue
    raise AssertionError(fault)
print("11 synthetic scenarios passed")
