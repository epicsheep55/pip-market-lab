"""Synthetic settlement calendars only. Python 3.12 -B -I -S."""
from decimal import Decimal as D
from itertools import product
from json import dumps
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def sale(date, amount, entry=None):
    return dict(exit=date + "T00:00Z", entry=entry, net=str(amount), debit=".50",
                credit=str(D(".50") + D(amount)))


def check(rows, window="restart"):
    key = ("daily", window, "kucoin", "0")
    return analyze({key: rows})["|".join(key)]


mixed = [sale("2026-08-03", ".07"), sale("2026-08-27", ".03"),
         sale("2026-09-01", ".10", "2026-08-31T00:00Z"), sale("2026-11-30", "-.15")]
out = check(mixed)
assert out["weakest_month"] == "2026-08"
assert (out["positive"], out["zero"], out["negative"]) == (2, 0, 2)
assert list(map(D, out["residuals"].values())) == [D("-.05"), D("-.05"), D(".05"), D(".20")]
assert check([])["zero"] == 4 and check([])["weakest_month"] == ""
single = check([sale("2026-09-01", ".000000000001")])
assert single["zero"] == 1 and single["positive"] == 3
assert single["weakest_month"] == "2026-09"
loss = check([sale("2026-09-11", "-.03"), sale("2026-09-13", ".01")])
assert loss["weakest_month"] == "" and loss["negative"] == 3 and loss["zero"] == 1
boundary = check([sale("2025-08-01", ".05"), sale("2026-08-01", "-.02")], "full")
assert D(boundary["residuals"]["2025-08"]) == D("-.02")
assert D(boundary["residuals"]["2026-08"]) == D(".05")

rules = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41")
cases = {k: mixed for k in product(rules, ("full", "restart"), ("kucoin", "binance"), ("0", "200"))}
result = analyze(cases)
dumps(result, allow_nan=False)
assert len(result) == 64
checked = 0
for key, records in cases.items():
    metrics = result["|".join(key)]
    assert len(metrics["residuals"]) == (16 if key[1] == "full" else 4)
    for month, residual in metrics["residuals"].items():
        total = sum(D(r["net"]) for r in records)
        omitted = sum(D(r["net"]) for r in records if r["exit"][:7] == month)
        assert D(residual) == total - omitted
        checked += 1

for bad in [sale("2026-12-01", ".02"), dict(mixed[0], net=".08"), dict(mixed[0], exit="")]:
    try:
        check([bad])
    except ValueError:
        continue
    raise AssertionError("accepted invalid settlement")
print("64 synthetic accounts,", checked, "omissions, 5 boundary cases, 3 rejections passed")
