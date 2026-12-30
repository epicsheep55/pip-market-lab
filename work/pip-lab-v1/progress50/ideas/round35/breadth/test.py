"""Synthetic coverage, exact-hour, deduplication and output checks."""
import csv
from decimal import Decimal as D
from io import StringIO


def test(project, emit, h):
    count = 0
    def check(value):
        nonlocal count
        if not value:
            raise AssertionError(count + 1)
        count += 1

    def reject(fn, *args):
        try:
            fn(*args)
        except ValueError:
            return True
        return False

    x, y = ("kucoin", "BTC", 0), ("binance", "BTC", 0)
    z, w = ("kucoin", "BTC", 6*h), ("kucoin", "ETH", 0)
    required = {x, y, z, w}
    records = [(*x, 0, "ok"), (*x, 200, "open"), (*y, 0, "close"), (*y, 200, "ok"),
               (*z, 0, "ok"), (*z, 200, "ok"), (*w, 0, "close"), (*w, 200, "open")]
    grid, hits, totals = project(required, records, 32*h)
    check(hits == {"kucoin": 2, "binance": 1})
    check(totals == {"ok": 4, "close": 2, "open": 2})
    check(grid["kucoin"]["BTC"] == {t*h for t in range(1, 32)})
    check(grid["binance"]["BTC"] == {t*h for t in range(1, 26)})
    check(not grid["kucoin"]["ETH"])
    check(reject(project, required, records[:-1], 32*h))
    check(reject(project, required, records + records[:1], 32*h))
    check(reject(project, required, records, 31*h))
    check(reject(project, required, [(*x, 0, "missing")] + records[1:], 32*h))
    prices = (D("1.00000000003"), D(2), D("0.5"), D("1.0050"))
    tape = [("BTC", h*i, prices) for i in range(1, 26)]
    result = StringIO()
    writer = csv.writer(result, lineterminator="\n")
    args = writer, "binance", grid["binance"]
    check(emit(*args, tape) == {"BTC": 25})
    lines = result.getvalue().splitlines()
    check(lines[0] == "binance,BTC,1970-01-01T01:00Z,1.00000000003,0.5,1.0050")
    check(lines[-1].split(",")[2] == "1970-01-02T01:00Z")
    check(reject(emit, *args, tape[:-1]))
    check(reject(emit, *args, tape + tape[-1:]))
    check(reject(emit, *args, [tape[1]] + tape[1:]))
    check(reject(emit, *args, [("ETH", h, prices)] + tape[1:]))
    for bad in (D("NaN"), D(0), D(-1), D(3)):
        check(reject(emit, *args, [("BTC", h, (bad, *prices[1:]))] + tape[1:]))
    return count
