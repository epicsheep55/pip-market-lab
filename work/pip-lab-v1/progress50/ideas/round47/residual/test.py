"""Synthetic ledgers only. Exercise the frozen R37/R41 arithmetic and symbol split."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from attribute47 import HEAD, fixed, prior, symbols

assert sha256((prior / "test.py").read_bytes()).hexdigest() == (
    "0f6e5c08980adbddee064c81ef6a7409e311afc7f94bd289b2b51dc6e1ef029d")
fixtures = run_path(str(prior / "test.py"))
example, stamp = fixtures["example"], fixtures["stamp"]


def split(books):
    summary = fixed.compare(*books)[0]
    return {row[0]: dict(zip(HEAD, row, strict=True)) for row in symbols(*books[:2], summary)}


class Split(unittest.TestCase):
    def test_switch_signed_legs(self):
        result = split(example())
        self.assertEqual(result["ZEC"]["switched_out_delta"], D("-.03"))
        self.assertEqual(result["ETH"]["switched_in_delta"], D("-.02"))
        self.assertEqual(result["ZEC"]["delta"], D("-.05"))
        self.assertEqual(result["ETH"]["added_delta"], D(".04"))
        self.assertEqual(sum(r["delta"] for r in result.values()), D(".06"))

    def test_unaffected_and_untraded(self):
        result = split(example())
        self.assertEqual(result["BTC"]["exact"], 1)
        self.assertEqual(result["BTC"]["delta"], 0)
        self.assertEqual(result["XRP"]["daily_sales"], 0)
        self.assertEqual(result["XRP"]["revised_sales"], 0)

    def test_different_credit_or_units(self):
        for field in ("credit", "units"):
            books = example()
            books[1][stamp(216)][field] = ".013"
            with self.assertRaises(AssertionError):
                split(books)

    def test_busy_requires_held_position(self):
        books = example()
        books[1][stamp(66)].update(exit=stamp(89), reason="stop")
        with self.assertRaises(AssertionError):
            split(books)

    def test_empty_and_tied_winners(self):
        empty = split(({}, {}, {}, {}, {}, {}))
        self.assertTrue(all(r["delta"] == 0 for r in empty.values()))
        equal, _, _ = fixtures["records"]([(0, "ZEC", ".05"), (30, "BNB", ".05")])
        account = fixed.totals(equal)
        self.assertEqual(account["top"], "BNB")
        self.assertEqual([account[x] for x in ("no_asset", "no_best", "no_zec")], [D("8.05")]*3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
