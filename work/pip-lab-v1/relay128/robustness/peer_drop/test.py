"""Synthetic transfers. Run with Python 3.12 -B -I -S."""
from decimal import Decimal as D
import json
from pathlib import Path
from runpy import run_path

analyze = run_path(str(Path(__file__).with_name("module.py")))["analyze"]


def stamp(day):
    return f"2026-08-{day:02}T00:00Z"


def sale(day, cents, symbol="ETH"):
    amount = D(cents) / 100
    return dict(symbol=symbol, entry=stamp(day-1), exit=stamp(day), net=str(amount),
                debit=".50", credit=str(D(".50") + amount))


def case(*sales):
    return dict(sales=sales, cash=str(8 + sum(D(s["net"]) for s in sales)), account={})


def fixed(start, count, cents):
    return dict(start=stamp(start), end=stamp(start+7), count=count, net=str(D(cents)/100), ties=1)


def pair(k, b, left, right):
    keys = [("24", "restart", name, "0") for name in ("kucoin", "binance")]
    result = analyze(dict(zip(keys, (k, b))), dict(zip(keys, (left, right))))
    return json.loads(json.dumps(result))["24|restart|0"]


k = case(sale(2, 3), sale(8, 8), sale(9, -2), sale(18, 1))
b = case(sale(2, 1), sale(9, -4), sale(18, 11))
disjoint = pair(k, b, fixed(2, 2, 11), fixed(16, 1, 11))
left, right = disjoint["kucoin_interval"], disjoint["binance_interval"]
assert disjoint["overlap_hours"] == disjoint["shared_settlements"] == 0
assert left["shared_settlements"] == 1 and left["shared_ids"][0]["exit"] == stamp(2)
assert D(left["other"]["net"]) == D(".01") and left["other"]["above_8"]
assert D(right["other"]["net"]) == D(".01") and right["other"]["above_8"]
assert not left["own"]["above_8"] and not right["own"]["above_8"]
k = case(sale(2, 6), sale(6, 7), sale(9, -10))
b = case(sale(2, -1), sale(6, 2), sale(10, 10), sale(12, -10))
partial = pair(k, b, fixed(2, 2, 13), fixed(5, 2, 12))
assert partial["overlap_hours"] == 96 and partial["shared_settlements"] == 1
assert partial["shared_ids"] == [dict(symbol="ETH", entry=stamp(5), exit=stamp(6))]
assert D(partial["binance_interval"]["other"]["net"]) == D("-.03")
assert D(partial["binance_interval"]["other"]["cash_after"]) == D(k["cash"]) == D("8.03")
assert D(partial["kucoin_interval"]["other"]["cash_after"]) == 8
assert not partial["kucoin_interval"]["other"]["above_8"]
same = pair(case(sale(7, 1)), case(sale(7, 2, "SOL")), fixed(2, 1, 1), fixed(2, 1, 2))
assert same["overlap_hours"] == 168 and same["shared_settlements"] == 0
assert pair(case(), case(), fixed(1, 0, 0), fixed(8, 0, 0))["overlap_hours"] == 0
for bad in (fixed(2, 2, 14), fixed(2, 3, 13), dict(fixed(2, 2, 13), end=stamp(8))):
    try:
        pair(k, b, bad, fixed(5, 2, 12))
    except ValueError:
        continue
    raise AssertionError("Invalid supplied benchmark accepted")
print("13 transfer checks and 3 rejection checks passed")
