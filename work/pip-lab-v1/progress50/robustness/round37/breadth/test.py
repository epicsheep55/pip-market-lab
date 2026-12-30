"""Synthetic hourly comparisons, with each mark supplied directly."""
from decimal import Decimal as D
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def row(feed, day=1, symbol="ETH", entry=1, second=False):
    date = f"2026-08-{day:02d}T"
    common = dict(micro="0", decision=date+"00:00Z", symbol=symbol,
                  entry=date+f"{entry:02d}:00Z", units="3" if second else "1")
    raw = ("100", "120", "80", "100") if second else ("121", "105", "120", "100")
    gross = ("60", "120", "0", "60") if second else ("11", "-5", "10", "-10")
    marks = {h: dict(common, horizon=str(h), feed=feed, raw_exit=x, gross=g)
             for h, x, g in zip((1, 4, 12, 24), raw, gross)}
    return dict(common, window="full", signal=feed, execution=feed, mode="daily",
                c2="80", c1="100", o0="100", c0="95", o1="80" if second else "110",
                marks=marks, gross=gross[-1])


def run_pair(k, b):
    data = {("full", "kucoin", "0"): k, ("full", "binance", "0"): b}
    return json.loads(json.dumps(analyze(data)))["full|0"]


class CommonDecisions(unittest.TestCase):
    def test_dollars_and_equal_weight_percent(self):
        data = run_pair([row("kucoin"), row("kucoin", 2, "ZEC", second=True)],
                        [row("binance", 2, "ZEC"), row("binance")])
        self.assertEqual([data[g]["n"] for g in ("all", "zec", "other")], [2, 1, 1])
        self.assertEqual(data["all"]["different_units"], 1)
        k = data["all"]["kucoin"]
        self.assertEqual((k["prior"], k["delay"]), ("80", "-50"))
        self.assertEqual(k["marks"], {"1": "71", "4": "115", "12": "10", "24": "50"})
        self.assertEqual(D(k["prior_pct"]), D("25"))
        self.assertEqual(D(k["delay_pct"]), D("-5"))
        self.assertEqual(D(k["marks_pct"]["1"]), D("17.5"))
        self.assertEqual(data["all"]["binance"]["delay"], "20")

    def test_strict_comparison_with_tie(self):
        k = run_pair([row("kucoin")], [row("binance")])["all"]["kucoin"]
        self.assertEqual(k["positive_delay_beats"], {"1": 0, "4": 1, "12": 1, "24": 1})

    def test_symbol_entry_and_decision_required(self):
        data = run_pair([row("kucoin"), row("kucoin", 2), row("kucoin", 3)],
                        [row("binance", 1, "ZEC"), row("binance", 2, entry=2), row("binance", 4)])
        self.assertEqual(data["all"]["n"], 0)
        self.assertIsNone(data["all"]["kucoin"]["delay_pct"])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            run_pair([row("kucoin")]*2, [row("binance")])

    def test_missing_mark(self):
        k = row("kucoin")
        del k["marks"][12]
        with self.assertRaises(ValueError):
            run_pair([k], [row("binance")])

    def test_wrong_lot(self):
        b = row("binance")
        b["marks"][4]["units"] = "10"
        with self.assertRaises(ValueError):
            run_pair([row("kucoin")], [b])

    def test_missing_control(self):
        with self.assertRaises(ValueError):
            run_pair([dict(row("kucoin"), c2="")], [row("binance")])

    def test_daily_endpoint(self):
        with self.assertRaises(ValueError):
            run_pair([dict(row("kucoin"), gross="-2")], [row("binance")])

    def test_wrong_feed(self):
        with self.assertRaises(ValueError):
            run_pair([row("kucoin")], [row("kucoin")])

    def test_absent_feed(self):
        with self.assertRaises(ValueError):
            analyze({("full", "kucoin", "0"): []})


if __name__ == "__main__":
    unittest.main()
