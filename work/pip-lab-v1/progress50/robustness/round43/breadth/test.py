"""Synthetic same-month deletion checks. No archives or historical cash inputs."""
from decimal import Decimal as D
from itertools import product
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def sale(month, net):
    return dict(exit=month+"-01T01:00Z", net=net, credit=str(D(".50")+D(net)), debit=".50")


def series(*values):
    return [sale(f"2026-{i:02d}", value) for i, value in enumerate(values, 8)]


def one(daily, changed, window="restart"):
    cases = {(rule, window, "kucoin", "0"): rows for rule, rows in
             (("daily", daily), ("r25", changed))}
    return analyze(cases)[f"r25|{window}|kucoin|0"]


class SameMonth(unittest.TestCase):
    def test_changed_leads_then_reverses(self):
        d = one(series(".06", "-.03", ".04"), series(".02", ".05", ".03"))
        self.assertEqual(d["diff"], "0.03")
        self.assertEqual((d["daily_best_month"], d["after_daily_best"]), ("2026-08", "0.07"))
        self.assertEqual((d["leader_best_month"], d["after_leader_best"]), ("2026-09", "-0.05"))
        self.assertEqual((d["reversals"], d["ties"]), (1, 0))

    def test_daily_leads_then_reverses(self):
        d = one(series(".08", "-.04", ".03"), series(".07", "-.02", "-.01"))
        self.assertEqual(d["diff"], "-0.03")
        self.assertEqual((d["daily_best_month"], d["after_daily_best"]), ("2026-08", "-0.02"))
        self.assertEqual((d["leader_best_month"], d["after_leader_best"]), ("2026-10", "0.01"))
        self.assertEqual(d["reversals"], 1)

    def test_earliest_positive_ties_and_empty_month(self):
        d = one(series(".01", ".01"), series(".05", ".05", "-.04"))
        self.assertEqual(d["daily_best_month"], "2026-08")
        self.assertEqual(d["leader_best_month"], "2026-08")
        self.assertEqual((d["ties"], d["reversals"]), (2, 0))
        self.assertEqual(d["residuals"]["2026-11"], d["diff"])

    def test_no_positive_daily(self):
        d = one(series("-.03", "0"), series("-.01", "0"))
        self.assertEqual(d["daily_best_month"], "")
        self.assertEqual(d["after_daily_best"], d["diff"])
        self.assertEqual(d["leader_best_month"], "2026-08")

    def test_no_overall_leader(self):
        d = one(series(".01", ".03"), series(".03", ".01"))
        self.assertEqual(d["leader_best_month"], "")
        self.assertEqual(d["after_leader_best"], d["diff"])
        self.assertEqual((d["reversals"], d["ties"]), (0, 2))

    def test_all_empty(self):
        d = one([], [], "full")
        self.assertEqual((len(d["residuals"]), d["ties"]), (16, 16))
        self.assertEqual((d["daily_best_month"], d["leader_best_month"]), ("", ""))

    def test_settlement_year_boundary(self):
        r = dict(sale("2026-01", ".04"), decision="2025-12-31T00:00Z", entry="2025-12-31T01:00Z")
        d = one([sale("2025-12", ".01")], [r], "full")
        self.assertEqual(d["leader_best_month"], "2026-01")
        self.assertEqual(d["after_leader_best"], "-0.01")

    def test_56_comparisons_against_direct_deletion(self):
        cases = {}
        for i, key in enumerate(product(("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41"),
                                        ("full", "restart"), ("kucoin", "binance"), ("0", "200"))):
            cases[key] = series(str(D(i % 13 - 6)/100), str(D(8 - i % 9)/100))
        result = json.loads(json.dumps(analyze(cases)))
        self.assertEqual(len(result), 56)
        checks = 0
        for name, d in result.items():
            case = tuple(name.split("|"))
            for month, remaining in d["residuals"].items():
                def omit(key):
                    return sum(D(r["net"]) for r in cases[key] if r["exit"][:7] != month)
                self.assertEqual(D(remaining), omit(case) - omit(("daily", *case[1:])))
                checks += 1
        self.assertEqual(checks, 560)

    def test_wrong_feed_control(self):
        with self.assertRaises(ValueError):
            analyze({("r25", "restart", "kucoin", "0"): [], ("daily", "restart", "binance", "0"): []})

    def test_incomplete_or_corrupt_settlement(self):
        with self.assertRaises(ValueError):
            one([], [dict(sale("2026-08", ".02"), credit=".51")])
        with self.assertRaises(ValueError):
            one([sale("2026-07", ".02")], [])


if __name__ == "__main__":
    unittest.main()
