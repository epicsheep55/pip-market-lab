"""Invented records only. No account, ledger or price readers are called."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare31 import evidence, shadows


def example():
    original = {"t": {"kucoin": "ZEC", "binance": "ZEC"},
                "u": {"kucoin": "ETH", "binance": ""}}
    choices = [dict(window="full", decision="t", kucoin="ZEC", binance="ZEC"),
               dict(window="restart", decision="t", kucoin="", binance=""),
               dict(window="full", decision="u", kucoin="ETH", binance="")]
    ledger = [dict(window=w, feed=f, decision=t, symbol=s, count=str(n),
                   base=str(b), extra=str(e), keep=str(k), observe="ignored")
              for w, f, t, s, n, b, e, k in [
                  ("full", "kucoin", "t", "ZEC", 1, 2, 1, 1),
                  ("full", "binance", "t", "ZEC", 3, 1, 1, 1),
                  ("restart", "kucoin", "t", "ZEC", 0, 0, 0, 0),
                  ("restart", "binance", "t", "ZEC", 1, 1, 0, 0),
                  ("full", "kucoin", "u", "ETH", 4, 1, 1, 1)]]
    return original, choices, ledger


class Evidence(unittest.TestCase):
    def test_one_pair_by_feed_and_fee(self):
        schedule, counts = shadows(*example())
        sales = {"t": {"symbol": "ZEC"}, "u": {"symbol": "ETH"}}
        for fee in ("0", "200"):
            k = ("full", "kucoin", fee)
            self.assertEqual(evidence(k, sales, schedule, counts), [*k, 2, 1, 1, 1, 1, 0])
        k = ("full", "binance", "0")
        self.assertEqual(evidence(k, {"t": sales["t"]}, schedule, counts), [*k, 1, 0, 1, 0, 0, 0])

    def test_reset_and_tie(self):
        schedule, counts = shadows(*example())
        for f in ("kucoin", "binance"):
            with self.assertRaises(AssertionError):
                evidence(("restart", f, "0"), {"t": {"symbol": "ZEC"}}, schedule, counts)

    def test_only_funded_sales(self):
        schedule, counts = shadows(*example())
        k = ("full", "kucoin", "0")
        self.assertEqual(evidence(k, {"u": {"symbol": "ETH"}}, schedule, counts),
                         [*k, 1, 0, 0, 0, 1, 0])

    def test_missing_or_duplicate(self):
        a, b, c = example()
        for broken in (c[:-1], c + c[:1]):
            with self.assertRaises(AssertionError):
                shadows(a, b, broken)

    def test_wrong_coin(self):
        schedule, counts = shadows(*example())
        with self.assertRaises(AssertionError):
            evidence(("full", "kucoin", "0"), {"t": {"symbol": "ETH"}}, schedule, counts)


if __name__ == "__main__":
    unittest.main(verbosity=2)
