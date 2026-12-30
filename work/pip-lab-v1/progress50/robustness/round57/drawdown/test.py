"""Synthetic cash movements only. Run with Python 3.12 -B -I -S."""
from decimal import Decimal as D
from json import dumps
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def sale(entry, exit_time, debit, credit, settled):
    return dict(entry=entry + ":00Z", exit=exit_time + ":00Z", debit=debit, credit=credit,
                net=str(D(credit) - D(debit)), settled=settled)


def run(rows):
    out = analyze({("daily", "kucoin", "0"): rows})["daily|kucoin|0"]
    dumps(out, allow_nan=False)
    return out


cross = sale("2025-11-30T20", "2025-12-01T00", ".60", ".64", "8.04")
stop = sale("2025-12-03T02", "2025-12-03T02", ".50", ".42", "7.96")
last = sale("2026-08-01T00", "2026-08-02T00", ".55", ".55", "7.96")
blocks = run([last, stop, cross])
a, b, c, d = blocks.values()
assert D(a["free_open"]) == 8 and D(a["free_change"]) == D("-.60")
assert D(a["min_free"]) == D("7.4") and (a["buys"], a["sales"]) == (1, 0)
assert D(b["free_open"]) == D("7.40") and D(b["free_change"]) == D(".56")
assert D(b["turnover"]) == D("1.56") and (b["buys"], b["sales"]) == (1, 2)
assert D(c["min_free"]) == D("7.96") and D(c["turnover"]) == 0
assert D(d["free_change"]) == 0 and D(d["turnover"]) == D("1.10")
assert D(d["min_free"]) == D("7.41") and (d["buys"], d["sales"]) == (1, 1)
same_hour = run([dict(stop, settled="7.92")])["B"]
assert D(same_hour["min_free"]) == D("7.50") and D(same_hour["free_close"]) == D("7.92")
assert all(D(p["min_free"]) == 8 for p in run([]).values())

for bad in ([dict(cross, net=".10")], [dict(cross, settled="8.03")], [cross, cross],
            [dict(cross, exit="")], [dict(last, exit="2026-12-01T00:00Z")]):
    try:
        run(bad)
    except ValueError:
        continue
    raise AssertionError("invalid ledger accepted")
print("3 synthetic account paths and 5 rejection scenarios passed")
