"""Synthetic distributions. Add --verify to read the sealed eight histories."""
import csv
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from itertools import combinations_with_replacement, product
import json
from pathlib import Path
import runpy
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
analyze = runpy.run_path(str(HERE / "module.py"))["analyze"]
key = ("full", "kucoin", "0")


def verify(rows, report):
    nums = [F(r["credit"]) - F(r["debit"]) for r in rows]
    assert report["n"] == len(nums)
    assert report["flat_n"] == nums.count(0)
    for name, group in (("", nums), ("win_", [v for v in nums if v > 0]),
                        ("loss_", [v for v in nums if v < 0])):
        if name:
            assert report[name + "n"] == len(group)
            assert F(report[name + "sum"]) == sum(group)
        value = report[name + "median"]
        assert (F(value) == median(group)) if group else (value == "")
    if nums:
        rounded = round(sum(nums) * 10**12 / len(nums))
        assert F(report["mean"]) == F(rounded, 10**12)
        assert len(report["mean"].split(".")[1]) == 12
    else:
        assert report["mean"] == ""


tested = 0
for size in range(8):
    for sample in combinations_with_replacement((-2, -1, 0, 1, 2), size):
        rows = [dict(credit=str(D(".5") + D(v).scaleb(-12)), debit=".5",
                     net=str(D(v).scaleb(-12))) for v in reversed(sample)]
        verify(rows, analyze({key: rows})["|".join(key)])
        tested += 1
try:
    analyze({key: [dict(credit=".5", debit=".6", net=".1")]})
except ValueError:
    pass
else:
    raise AssertionError("signed mismatch accepted")
print(tested, "synthetic distributions passed, incorrect net rejected")

if "--verify" in sys.argv:
    base = HERE.parents[2] / "ideas/round47"
    def pinned(name, pin):
        data = (base / name).read_bytes()
        assert sha256(data).hexdigest() == pin
        return data
    release = json.loads(pinned("Release.json", "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"))
    assert release["agreement"] == "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"
    pinned("Agreement.json", release["agreement"])
    def read(name):
        return csv.DictReader(StringIO(pinned(name, release["files"][name]).decode("utf-8-sig")))
    def identity(row):
        return tuple(row[k] for k in ("window", "feed", "micro"))
    cases = {k: [] for k in product(("full", "restart"), ("kucoin", "binance"), ("0", "200"))}
    for row in read("Sales.csv"):
        cases[identity(row)].append(row)
    results = json.loads(json.dumps(analyze(cases)))
    seen = set()
    for account in read("Accounts.csv"):
        k = identity(account)
        assert k not in seen
        seen.add(k)
        summary = results["|".join(k)]
        verify(cases[k], summary)
        assert int(account["sales"]) == summary["n"]
        assert int(account["positive"]) == summary["win_n"]
        assert F(account["cash"]) == 8 + F(summary["win_sum"]) + F(summary["loss_sum"])
        assert int(account["missing"]) == int(account["unresolved"]) == 0
        print("|".join(k), summary)
    assert seen == cases.keys()
