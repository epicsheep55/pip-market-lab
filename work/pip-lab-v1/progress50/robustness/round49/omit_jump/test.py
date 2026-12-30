"""Synthetic tests. Optional --audit verifies the pinned release and reports persistence."""
import csv
from decimal import Decimal as D
from hashlib import sha256
import io
from itertools import groupby, product
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from module import analyze


def sale(date, gain, symbol="ETH"):
    return dict(exit=date + "T00:00Z", debit=".5", credit=str(D(".5") + D(gain)), net=gain, symbol=symbol)


def compute(rows):
    return json.loads(json.dumps(analyze({("kucoin", "0"): rows}), allow_nan=False))["kucoin|0"]


class Windows(unittest.TestCase):
    def test_empty_all_starts(self):
        cases = {key: [] for key in product(("kucoin", "binance"), ("0", "200"))}
        data = analyze(cases)
        self.assertEqual(sum(map(len, data.values())), 52)
        for group in data.values():
            for x in group.values():
                self.assertEqual(x, dict(sale="", symbol="", month="", sale_net="0", month_net="0",
                                         less_sale="0", less_month="0"))

    def test_independent_and_no_positive(self):
        x = compute([sale("2025-08-03", ".30"), sale("2025-08-09", "-.25"),
                     sale("2025-09-01", ".12"), sale("2025-12-01", "-.04")])
        self.assertEqual(x["2025-08"]["month"], "2025-09")
        self.assertEqual(D(x["2025-08"]["less_sale"]), D("-.13"))
        self.assertEqual(D(x["2025-08"]["less_month"]), D(".05"))
        self.assertEqual(x["2025-12"]["sale"], "")
        self.assertEqual(D(x["2025-12"]["less_sale"]), D("-.04"))

    def test_positive_sale_flat_month(self):
        x = compute([sale("2026-01-01", ".1"), sale("2026-01-03", "-.1")])["2025-12"]
        self.assertEqual((x["month"], x["month_net"], x["less_month"]), ("", "0", "0"))
        self.assertEqual(D(x["less_sale"]), D("-.1"))

    def test_utc_ties_and_endpoints(self):
        a = sale("2026-08-01", ".20", "ZEC")
        a["entry"] = "2026-07-31T00:00Z"
        x = compute([sale("2026-11-30", ".20"), a])
        self.assertEqual(x["2026-08"]["symbol"], "ZEC")
        self.assertEqual(x["2026-08"]["month"], "2026-08")
        self.assertEqual(x["2026-04"]["sale"], "")
        self.assertEqual(x["2026-05"]["sale"], a["exit"])
        self.assertEqual(sum(bool(v["sale"]) for v in x.values()), 4)

    def test_malformed(self):
        a = sale("2025-08-01", ".01")
        for rows in ([a, a], [dict(a, credit="NaN")], [dict(a, net="0")], [dict(a, window="restart")],
                     [sale("2026-12-01", ".01")]):
            with self.assertRaises(ValueError):
                compute(rows)


def audit():
    source = HERE.parents[2] / "ideas/round47"
    def pinned(name, expected):
        raw = (source / name).read_bytes()
        assert sha256(raw).hexdigest() == expected
        return raw
    release = json.loads(pinned("Release.json", "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"))
    pinned("Agreement.json", "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a")
    data = pinned("Sales.csv", release["files"]["Sales.csv"])
    cases = {k: [] for k in product(("kucoin", "binance"), ("0", "200"))}
    for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
        if row["window"] == "full":
            cases[row["feed"], row["micro"]].append(row)
    result = analyze(cases)
    assert len(result) == 4 and all(len(group) == 13 for group in result.values())
    for key, group in result.items():
        rows = cases[tuple(key.split("|"))]
        index = lambda label: 12 * int(label[:4]) + int(label[5:7])
        for start, x in group.items():
            # Independent integer arithmetic, including the no-deletion alternative.
            sales = [r for r in rows if 0 <= index(r["exit"]) - index(start) < 4]
            gains = [int(D(r["net"]) * 10**12) for r in sales]
            assert all(D(r["net"]) * 10**12 == v for r, v in zip(sales, gains))
            total = sum(gains)
            one = min([total] + [sum(gains[:i] + gains[i+1:]) for i in range(len(gains))])
            by_month = min([total] + [sum(v for r, v in zip(sales, gains) if r["exit"][:7] != m)
                                     for m in {r["exit"][:7] for r in sales}])
            assert D(x["less_sale"]) * 10**12 == one and D(x["less_month"]) * 10**12 == by_month
            assert D(x["sale_net"]) * 10**12 == total - one
            assert D(x["month_net"]) * 10**12 == total - by_month
        for metric in ("less_sale", "less_month"):
            amounts = {m: D(x[metric]) for m, x in group.items()}
            lo, hi = min(amounts, key=amounts.get), max(amounts, key=amounts.get)
            print(key, metric, sum(n > 0 for n in amounts.values()), "positive",
                  "low", lo, amounts[lo], "high", hi, amounts[hi], "last", amounts["2026-08"])
    for metric in ("less_sale", "less_month"):
        starts = list(next(iter(result.values())))
        wins = [all(D(group[m][metric]) > 0 for group in result.values()) for m in starts]
        streak = max((len(list(g)) for flag, g in groupby(wins) if flag), default=0)
        print(metric, "all four", [s for s, w in zip(starts, wins) if w], "longest", streak)


if __name__ == "__main__":
    if sys.argv[1:] == ["--audit"]:
        audit()
    else:
        unittest.main()
