import csv
import json
import sys
import unittest
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze, _cohort


def sale(day, symbol, *amounts):
    d = datetime(2026, 8, day)
    def stamp(t):
        return (d + timedelta(hours=t)).strftime("%Y-%m-%dT%H:%MZ")
    if len(amounts) == 1:
        amounts *= 4
    marks = {}
    for h, net in zip((1, 4, 12, 24), amounts, strict=True):
        marks[h] = dict(exit=stamp(1 + h), reason="time", sell="1",
                        credit=str(D(".55") + D(net)), net=net, gross=str(D(net) + D(".002")))
    return dict(decision=stamp(0), symbol=symbol, debit=".55", net=amounts[-1], marks=marks)


def results(*rows):
    case = ("restart", "kucoin", "0")
    return json.loads(json.dumps(analyze({case: list(rows)}), allow_nan=False))["|".join(case)]


class Sensitivity(unittest.TestCase):
    def test_empty(self):
        x = results()["1"]["all"]
        self.assertEqual((x["count"], x["net"], x["best"], x["worst"]), (0, "0", None, None))

    def test_singleton(self):
        x = results(sale(1, "ZEC", ".1"))["4"]["zec"]
        self.assertEqual((x["no_best"], x["sign_no_best"], x["worst"]), ("0", 0, None))
        self.assertTrue(x["best_changes_sign"])
        self.assertFalse(x["worst_changes_sign"])

    def test_extremes_are_separate(self):
        x = results(sale(1, "SOL", ".20"), sale(3, "ZEC", "-.15"), sale(5, "ETH", ".01"))["12"]
        self.assertEqual([D(x["all"][k]) for k in ("net", "no_best", "no_worst")],
                         [D(".06"), D("-.14"), D(".21")])
        self.assertEqual(x["all"]["worst"]["symbol"], "ZEC")
        self.assertTrue(x["all"]["best_changes_sign"])
        self.assertFalse(x["other"]["best_changes_sign"])
        self.assertIsNone(x["other"]["worst"])
        self.assertIsNone(x["zec"]["best"])

    def test_ties_drop_one_earliest(self):
        rows = [sale(i, "SOL", ".1" if i < 5 else "-.2") for i in (7, 3, 5, 1)]
        x = results(*rows)["1"]["all"]
        self.assertEqual(x["best"]["decision"], rows[3]["decision"])
        self.assertEqual(x["worst"]["decision"], rows[2]["decision"])
        self.assertEqual((D(x["no_best"]), D(x["no_worst"])), (D("-.3"), D(0)))
        self.assertTrue(x["worst_changes_sign"])

    def test_zero_only(self):
        x = results(sale(1, "ETH", "0"))["12"]["other"]
        self.assertEqual((x["best"], x["worst"], x["sign"]), (None, None, 0))
        self.assertFalse(x["best_changes_sign"] or x["worst_changes_sign"])

    def test_each_horizon_uses_its_own_extreme(self):
        a = sale(1, "ZEC", ".04", "-.1", ".01", "-.1")
        b = sale(3, "SOL", "-.03", ".05", "-.01", ".03")
        x = results(a, b)
        self.assertEqual([v["all"]["sign"] for v in x.values()], [1, -1, 0, -1])
        self.assertEqual([v["all"]["best"]["symbol"] for v in x.values()],
                         ["ZEC", "SOL", "ZEC", "SOL"])
        self.assertTrue(x["24"]["all"]["worst_changes_sign"])
        self.assertTrue(x["12"]["all"]["worst_changes_sign"])
        self.assertTrue(x["12"]["all"]["best_changes_sign"])

    def test_fractional_boundary(self):
        x = results(sale(1, "XRP", ".100000000001"), sale(3, "SOL", "-.1"))["24"]["all"]
        self.assertEqual((x["net"], x["sign"]), ("0.000000000001", 1))

    def test_duplicate_blocked(self):
        with self.assertRaises(ValueError):
            results(sale(1, "SOL", ".1"), sale(1, "ETH", ".1"))

    def test_incomplete_or_wrong_mark_withheld(self):
        for field, bad in (("net", "NaN"), ("exit", ""), ("credit", ".1"), ("sell", None)):
            record = sale(1, "SOL", ".1")
            record["marks"][4][field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                results(record)
        record = sale(1, "ETH", ".1")
        del record["marks"][12]
        with self.assertRaises(ValueError):
            results(record)

    def test_wrong_daily_or_feed_withheld(self):
        for field, bad in (("net", ".2"), ("execution", "binance")):
            record = sale(1, "XRP", ".1")
            record[field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                results(record)


class RecordedEndpoint(unittest.TestCase):
    def test_all_single_omissions_at_24_hours(self):
        # Only original 24-hour outcomes. No interim marks constructed.
        path = Path(__file__).resolve().parents[3] / "source" / "Sales.csv"
        groups = defaultdict(list)
        with path.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if r["mode"] == "daily" and r["signal"] == r["execution"]:
                    groups[r["window"], r["signal"], r["micro"]].append(r)
        self.assertEqual(len(groups), 8)
        self.assertEqual(sum(map(len, groups.values())), 949)
        changes = []
        for key, rows in groups.items():
            for group in ("all", "zec", "other"):
                cohort = [r for r in rows if group == "all" or (r["symbol"] == "ZEC") == (group == "zec")]
                result = _cohort(sorted((r["decision"], r["symbol"], D(r["net"])) for r in cohort))
                gains = [D(r["credit"]) - D(r["debit"]) for r in cohort]
                self.assertEqual(D(result["net"]), sum(gains))
                residuals = [sum(gains)] + [sum(gains[:i] + gains[i+1:]) for i in range(len(gains))]
                for name, expected in (("best", min(residuals)), ("worst", max(residuals))):
                    self.assertEqual(D(result["no_" + name]), expected)
                    if result[name + "_changes_sign"]:
                        changes.append((key[0], group, name, result[name]["decision"]))
        self.assertEqual(changes, [("restart", "zec", "worst", "2026-08-05T12:00Z")] * 4)


if __name__ == "__main__":
    unittest.main()
