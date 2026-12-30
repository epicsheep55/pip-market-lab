import json
import runpy
from decimal import Decimal as D
from pathlib import Path


api = runpy.run_path(str(Path(__file__).with_name("module.py")))
analyze, keys = api["analyze"], api["FULL"]


def trades(entries):
    cash = D(8)
    rows = []
    for entry, symbol, gain in entries:
        cash += D(gain)
        rows.append(dict(entry=entry+":00Z", symbol=symbol, debit=".60", credit=str(D(".60")+D(gain)),
                         net=gain, settled=str(cash)))
    return rows


def report(rows):
    cases = {k: [] for k in keys}
    cases["daily", "full", "kucoin", "0"] = rows
    cases["daily", "restart", "kucoin", "0"] = trades([("2026-10-01T13", "ZEC", ".55")])
    result = json.loads(json.dumps(analyze(cases)))
    assert len(result) == 36 and all("|full|" in k for k in result)
    assert result["daily|full|kucoin|200"]["cash"] == "8"
    return result["daily|full|kucoin|0"]


rows = trades([
    ("2025-08-31T01", "ZEC", "-.07"),
    ("2025-08-31T19", "ZEC", ".25"),
    ("2025-09-02T01", "SOL", "-.05"),
    ("2025-09-02T07", "ZEC", ".20"),
    ("2025-09-05T01", "ZEC", ".20"),
    ("2025-09-07T01", "ZEC", ".11"),
    ("2025-09-10T01", "ZEC", "-.05"),
    ("2025-09-10T19", "ZEC", ".05"),
    ("2025-09-13T07", "ZEC", "-.12"),
])
rows[1]["exit"] = "2025-09-01T19:00Z"
r = report(rows)
assert (r["n"], r["zec_n"], r["zec_winners"], r["zec_days"], r["positive_days"]) == (9,8,5,6,4)
assert r["top3_positive"] == [{"date":d, "net":n} for d,n in
    (("2025-09-02","0.20"), ("2025-09-05","0.20"), ("2025-08-31","0.18"))]
assert r["strongest_date"] == "2025-09-02" and D(r["strongest_net"]) == D(".20")
assert D(r["zec"]) == D(".57") and D(r["other"]) == D("-.05")
assert D(r["cash"]) == D("8.52") and D(r["cash_without_date"]) == D("8.32")
assert D(r["cash_without_zec"]) == D("7.95")

r = report(trades([("2026-11-01T01","ZEC","-.11"), ("2026-11-01T19","ZEC",".09")]))
assert r["strongest_date"] == "" and r["strongest_net"] == "0" and r["top3_positive"] == []
assert r["zec_winners"] == 1 and r["positive_days"] == 0 and r["cash_without_date"] == r["cash"]
assert D(r["cash_without_zec"]) == 8
r = report(trades([("2026-08-01T07","SOL",".04")]))
assert r["zec_days"] == r["zec_n"] == 0 and r["cash"] == r["cash_without_zec"]
r = report(trades([("2026-11-29T07","ZEC",".000000000001")]))
assert r["strongest_net"] == "0.000000000001" and D(r["cash_without_date"]) == 8
r = report([])
assert r["cash"] == "8" and r["n"] == 0
bad = (dict(credit="NaN"), dict(net=".123"), dict(settled="8"),
       dict(entry="2025-07-31T19:00Z"), dict(entry="2026-12-01T01:00Z"),
       dict(entry="2025-08-31T01:01Z"), dict(symbol=""))
for changes in bad:
    try:
        report([dict(rows[0], **changes)])
    except ValueError:
        continue
    raise AssertionError(changes)
for cases in ({}, {k:[rows[0], rows[0]] for k in keys}):
    try:
        analyze(cases)
    except ValueError:
        continue
    raise AssertionError("Expected missing case or duplicate purchase to fail")
print("14 synthetic scenarios passed")
