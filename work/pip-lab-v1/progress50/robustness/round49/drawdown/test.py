"""Synthetic overlapping calendars only. Run with Python 3.12 -B -I -S."""
from decimal import Decimal as D
from itertools import product
from json import dumps
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def sale(entry, exit_date, net):
    return dict(entry=entry + "T00:00Z", exit=exit_date + "T00:00Z", units="1",
                symbol="SOL", debit=".50", credit=str(D(".50") + D(net)), net=net)


rows = [sale("2025-08-01", "2025-08-02", "-.01"),
        sale("2025-08-31", "2025-09-01", ".04"),
        sale("2025-11-29", "2025-11-30", ".02"),
        sale("2025-11-30", "2025-12-01", "-.03"),
        sale("2026-07-31", "2026-08-01", ".000000000001"),
        sale("2026-11-29", "2026-11-30", ".06")]
cases = {k: rows for k in product(("kucoin", "binance"), ("0", "200"))}
out = analyze(cases)
dumps(out, allow_nan=False)
assert len(out) == 4
calendar = out["kucoin|0"]
assert calendar["2025-08"] == dict(overlap_n=0, in_n=3, out_n=0, in_net="0.05", out_net="0")
assert calendar["2025-09"] == dict(overlap_n=2, in_n=1, out_n=1, in_net="-0.03", out_net="-0.01")
assert calendar["2025-10"]["out_net"] == "0.04"
assert calendar["2026-05"]["in_net"] == "0.000000000001"
assert calendar["2026-08"]["overlap_n"] == 1
for calendar in out.values():
    value, count = D(0), 0
    for i, (start, record) in enumerate(calendar.items()):
        year, month = map(int, start.split("-"))
        eligible = [r for r in rows if 0 <= (int(r["exit"][:4]) - year) * 12
                    + int(r["exit"][5:7]) - month < 4]
        assert count == record["overlap_n"] + record["out_n"]
        count = record["overlap_n"] + record["in_n"]
        value += D(record["in_net"]) - D(record["out_net"])
        assert count == len(eligible) and value == sum(D(r["net"]) for r in eligible)
empty = analyze({("binance", "0"): []})["binance|0"]
assert len(empty) == 13 and all(not any(map(D, r.values())) for r in empty.values())
for bad in (rows[:1] * 2, [dict(rows[0], net=".01")], [sale("2026-11-30", "2026-12-01", ".01")]):
    try:
        analyze({("kucoin", "0"): bad})
    except ValueError:
        continue
    raise AssertionError("invalid lot accepted")
print("52 synthetic windows including 48 changes, 13 empty windows and 3 rejections passed")
