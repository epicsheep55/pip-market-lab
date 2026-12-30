import json
import runpy
from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path

api = runpy.run_path(str(Path(__file__).with_name("module.py")))
analyze = api["analyze"]


def path(*events):
    rows = []
    cash = D(8)
    for i, (coin, gain, reason) in enumerate(events):
        cash += D(gain)
        rows.append(dict(decision=f"d{i}", symbol=coin, reason=reason, net=gain,
                         credit=str(D(".60")+D(gain)), debit=".60", settled=str(cash)))
    return dict(sales=rows, cash=str(cash), halt="")


def inputs():
    cases, paths = {}, {}
    for key in api["CELLS"]:
        one = path(("ZEC",".12","time"), ("XRP","-.09","stop"), ("SOL",".02","time"))
        paths[key + ("one",)] = one
        paths[key + ("two",)] = path()
        cases[key] = {1:dict(sales=deepcopy(one["sales"]), account=dict(cash=one["cash"])), 2:{}}
        if key[1] == "kucoin":
            paths[key + ("odd",)] = path(("ZEC",".18","time"), ("XRP","-.04","time"),
                                         ("SOL","-.02","stop"), ("BTC",".01","time"))
            paths[key + ("even",)] = path(("ZEC",".09","time"), ("XRP","-.18","stop"),
                                          ("SOL",".02","time"))
        else:
            paths[key + ("odd",)] = path(("ZEC",".11","time"), ("XRP","-.10","stop"),
                                         ("SOL",".03","time"))
            paths[key + ("even",)] = deepcopy(one)
    return cases, paths


cases, paths = inputs()
out = json.loads(json.dumps(analyze(cases, paths)))
assert len(out) == 16
ko, bo, ke, be = (out["full|"+s+"|0|"+p] for p in ("odd","even") for s in ("kucoin","binance"))
assert list(map(D, (ko["total"], ko["zec"], ko["xrp"], ko["other"], ko["stop_delta"]))) == [
    D(".08"), D(".06"), D(".05"), D("-.03"), D(".07")]
assert D(ko["total"]) - D(ko["stop_delta"]) == D(".01")
assert D(bo["total"]) == D("-.01") and D(bo["stop_delta"]) == D("-.01")
assert D(ke["total"]) == D("-.12") and all(D(v) == 0 for v in be.values())
for omitted, expected in (("zec",".02"), ("xrp",".03")):
    remaining = [(D(row["total"]) - D(row[omitted])) for row in (ko,bo)]
    assert remaining == [D(expected), D(0)]

key = api["CELLS"][0]
cases, paths = inputs()
paths[key+("odd",)] = dict(sales=[], cash=None, halt="d2")
assert all(x is None for x in analyze(cases,paths)["full|kucoin|0|odd"].values())
cases, paths = inputs()
paths[key+("one",)] = dict(sales=[], cash=None, halt="d0")
assert all(v is None for p in ("odd","even")
           for v in analyze(cases,paths)["full|kucoin|0|"+p].values())
cases, paths = inputs()
paths[key+("odd",)] = path()
assert D(analyze(cases,paths)["full|kucoin|0|odd"]["total"]) == D("-.05")

faults = ("profit", "charge", "reason", "duplicate", "cash", "control", "missing")
for fault in faults:
    cases, paths = inputs()
    p = paths[key+("odd",)]
    if fault == "profit":
        p["sales"][0]["net"] = ".1"
    if fault == "charge":
        p["sales"][0]["debit"] = "NaN"
    if fault == "reason":
        p["sales"][0]["reason"] = "unknown"
    if fault == "duplicate":
        p["sales"].append(p["sales"][0])
    if fault == "cash":
        p["cash"] = "8"
    if fault == "control":
        cases[key][1]["sales"][0]["symbol"] = "BTC"
    if fault == "missing":
        del cases[key]
    try:
        analyze(cases,paths)
    except ValueError:
        continue
    raise AssertionError(fault)
print("11 synthetic scenarios passed")
