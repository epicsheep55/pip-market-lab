import json
import runpy
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product
from pathlib import Path


analyze = runpy.run_path(str(Path(__file__).with_name("module.py")))["analyze"]
keys = tuple(product(("24", "48", "72"), ("full", "restart"),
                     ("kucoin", "binance"), ("0", "200")))


def stamp(hour):
    t = datetime(2026, 8, 10) + timedelta(hours=hour)
    return t.strftime("%Y-%m-%dT%H:00Z")


def sale(hour, symbol, net):
    return dict(symbol=symbol, entry=stamp(hour-2), exit=stamp(hour),
                credit=str(D(".60")+D(net)), debit=".60", net=net)


def fixtures(rows, count, amount):
    case = dict(sales=rows, account={}, cash=str(8 + sum(D(r["net"]) for r in rows)))
    window = dict(start=stamp(0), end=stamp(168), net=amount, count=count, ties=1)
    return {k: case for k in keys}, {k: window for k in keys}


def report(rows, count, amount):
    result = json.loads(json.dumps(analyze(*fixtures(rows, count, amount))))
    assert len(result) == 24
    return result["24|full|kucoin|0"]


mixed = [sale(-1,"SOL","-.12"), sale(0,"ZEC",".25"), sale(8,"XRP","-.04"),
         sale(40,"BTC",".25"), sale(77,"ZEC","-.1"), sale(167,"SOL","0"),
         sale(168,"BTC","-.30")]
r = report(mixed, 5, ".36")
assert r["exit_dates"] == 4 and (r["wins"],r["losses"],r["flats"]) == (2,2,1)
assert r["best_symbol"] == "ZEC" and r["best_ties"] == 2 and r["best_exit"] == stamp(0)
assert r["top_coin"] == "BTC" and D(r["top_coin_net"]) == D(".25")
assert D(r["largest_loss"]) == D("-.1") and r["loss_symbol"] == "ZEC"
assert D(r["less_best"]) == D(".11") and r["positive_without_best"]
assert D(r["remaining_by_coin"]["ZEC"]) == D("-.1")
assert r == report(mixed[::-1], 5, ".36")
r = report([sale(10,"SOL",".01")], 1, ".01")
assert r["less_best"] == "0" and not r["positive_without_best"] and r["largest_loss"] == "0"
r = report([sale(12,"BTC","-.01"), sale(42,"BTC","0")], 2, "-.01")
assert not r["top_coin"] and not r["best_symbol"] and r["best_ties"] == 0
assert r["less_best"] == r["net"]
r = report([], 0, "0")
assert r["exit_dates"] == 0 and r["by_coin"] == {} and r["best_sale"] == "0"
r = report([sale(0,"XRP",".12"), sale(80,"BTC",".12")], 2, ".24")
assert r["top_coin"] == "BTC" and r["best_symbol"] == "XRP"
r = report([sale(0,"ZEC",".08"), sale(12,"SOL","-.08")], 2, "0")
assert D(r["less_best"]) == D("-.08") and not r["positive_without_best"]

for fault in ("count","net","duration","sale","cash","duplicate","missing","time"):
    rows = [sale(0,"BTC",".12")]
    cases, best = fixtures(rows, 1, ".12")
    key = keys[0]
    if fault == "count":
        best[key]["count"] = 2
    elif fault == "net":
        best[key]["net"] = "0"
    elif fault == "duration":
        best[key]["end"] = stamp(167)
    elif fault == "sale":
        rows[0]["debit"] = ".55"
    elif fault == "cash":
        cases[key]["cash"] = "8"
    elif fault == "duplicate":
        rows.append(rows[0])
    elif fault == "missing":
        del best[key]
    elif fault == "time":
        rows[0]["exit"] = "2026-08-10T00:59Z"
    try:
        analyze(cases,best)
    except ValueError:
        continue
    raise AssertionError(fault)
print("15 synthetic scenarios passed across 24 case labels")
