"""Run under Python 3.12 -B -I -S. Altered tables exist in memory only."""
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path
import json
import unittest
from unittest.mock import patch


a = run_path(str(Path(__file__).with_name("audit.py")))


class DailyTests(unittest.TestCase):
    def test_eight_exact_cases(self):
        r = a["proof"]()
        self.assertEqual(json.loads(json.dumps(r, allow_nan=False)), r)
        self.assertEqual(r["full"], dict(above_cash=4, above_passive=4, passive_below_cash=4,
                                        at_least_100=4, gross_loss=0, net_loss=0,
                                        positive_erased_by_cost=0))
        self.assertEqual(r["restart"], dict(above_cash=0, above_passive=0, passive_below_cash=4,
                                           at_least_100=0, gross_loss=4, net_loss=4,
                                           positive_erased_by_cost=0))
        self.assertEqual([x["sales"] for x in r["cases"]], [203, 202, 202, 202, 35, 35, 35, 35])
        self.assertEqual([(x["window"], x["feed"], str(x["micro"])) for x in r["cases"]],
                         list(a["_KEYS"]))

    def test_passive_matches_each_start_feed_and_cost(self):
        cases = a["proof"]()["cases"]
        expected = {("full", "kucoin"): D("7.70362283"),
                    ("full", "binance"): D("7.70353286"),
                    ("restart", "kucoin"): D("7.98956000"),
                    ("restart", "binance"): D("7.98932008")}
        for case in cases:
            base = expected[case["window"], case["feed"]]
            round_trip = D("0.0004") if case["micro"] == 200 else D(0)
            self.assertEqual(D(case["passive"]), base - round_trip)
            self.assertEqual(D(case["fixed_in_cost"]), round_trip * case["sales"])
            self.assertEqual(D(case["cash"]), D(case["passive"]) + D(case["over_passive"]))

    def test_losses_before_charges(self):
        for case in a["proof"]()["cases"]:
            self.assertEqual(D(case["net"]) + D(case["cost"]), D(case["gross"]))
            self.assertEqual(D(case["cash"]) - 8, D(case["net"]))
            if case["window"] == "restart":
                self.assertLess(D(case["net"]), D(case["gross"]))
                self.assertLess(D(case["gross"]), 0)

    def test_total_change_is_not_just_the_fixed_charge(self):
        base, extra = a["proof"]()["cases"][:2]
        self.assertNotEqual(D(base["cash"]) - D(extra["cash"]), D(extra["fixed_in_cost"]))
        self.assertNotEqual(base["sales"], extra["sales"])
        self.assertNotEqual(base["gross"], extra["gross"])

    def test_thresholds_strict_except_sales(self):
        classify = a["_classify"]
        tie = classify(D(8), D(8), D("0.01"), 100)
        self.assertFalse(tie["above_cash"] or tie["above_passive"])
        self.assertTrue(tie["at_least_100"] and tie["positive_erased_by_cost"])
        weaker = classify(D("7.99"), D("7.98"), D("0.001"), 99)
        self.assertTrue(weaker["above_passive"] and weaker["positive_erased_by_cost"])
        self.assertFalse(weaker["above_cash"] or weaker["at_least_100"])
        tiny = classify(D("8.000000000001"), D(8), D("0.01"), 100)
        self.assertTrue(tiny["above_cash"] and tiny["above_passive"])

    def test_records_must_be_complete_and_balanced(self):
        raw = a["_read"]("source/Accounts.csv")
        for before, after in (("7.70322283", "7.70322284"),
                              ("9.009320357118", "9.009320357119"),
                              ("0.492135111882", "0.492135111881"),
                              ("full,kucoin,kucoin,daily,0,", "full,kucoin,kucoin,daily,200,"),
                              ("full,kucoin,kucoin,daily,0,", "full,kucoin,binance,daily,0,"),
                              ("7.486495371618,0,0,281,0", "7.486495371618,0,1,281,0")):
            altered = raw.replace(before, after, 1)
            self.assertNotEqual(raw, altered)
            with self.subTest(field=before), self.assertRaises(ValueError):
                a["_audit"](altered)

    def test_broken_plan_and_receipt_links(self):
        docs = {name: a["_read"](name) for name in a["SOURCES"]}
        for name, field in (("Agreement", "primary"), ("Receipt", "inputs"),
                            ("Choices", "inputs"), ("Inputs", "study")):
            key = "source/" + name + ".json"
            with self.subTest(name=name), self.assertRaises(ValueError):
                a["_chain"](docs | {key: docs[key] | {field: "0"*64}})
        with patch.object(Path, "read_bytes", return_value=b"{}"), self.assertRaises(ValueError):
            a["proof"]()


if __name__ == "__main__":
    unittest.main()
