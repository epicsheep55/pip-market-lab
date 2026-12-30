"""Synthetic settlement tests. No historical prices, sales, or selection results."""
from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path
import runpy

module = runpy.run_path(str(Path(__file__).with_name("module.py")))
ledger, compare = module["_ledger"], module["_compare"]
months = ("2026-08", "2026-09", "2026-10")
first = dict(entry="2026-08-31T07:00Z", exit="2026-09-01T07:00Z",
             debit="0.6", credit="0.615", net="0.015")
second = dict(entry="2026-09-01T13:00Z", exit="2026-09-02T13:00Z",
              debit="0.6", credit="0.585", net="-0.015")
third = dict(entry="2026-10-08T07:00Z", exit="2026-10-09T07:00Z",
             debit="0.6", credit="0.589999999999", net="-0.010000000001")
actual = ledger([first, second, third], months)
assert actual == {"2026-08": [0, 0], "2026-09": [2, 0], "2026-10": [1, D("-0.010000000001")]}
prior = {m: dict(old_sales=str(n), old_net=str(v), old_no_sales=str(int(n == 0)),
                 old_days=str(days), old_reviews=str(days * 4))
         for m, (n, v), days in zip(months, actual.values(), (31, 30, 31), strict=True)}
assert compare(actual, prior, "old") == 3
for field, damaged in (("old_net", "-0.010000000000"), ("old_sales", "0"),
                       ("old_no_sales", "1"), ("old_reviews", "120"), ("old_days", "30"),
                       ("missing", "")):
    altered = deepcopy(prior)
    if field == "missing":
        del altered["2026-08"]
    else:
        altered["2026-10"][field] = damaged
    try:
        compare(actual, altered, "old")
    except ValueError:
        pass
    else:
        raise AssertionError(field)
for damaged in (dict(first, net="0"), dict(first, exit="2026-11-01T00:00Z"),
                dict(first, exit="2026-09-01T07:00")):
    try:
        ledger([damaged], months)
    except ValueError:
        pass
    else:
        raise AssertionError(damaged)
print("Three calendar months, six damaged tables and three invalid sales passed")
