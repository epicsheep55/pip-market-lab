"""Fictitious purchases only. No archived inputs or simulations."""
from datetime import datetime, timedelta, UTC
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from attribute37 import compare, totals


def stamp(h):
    return (datetime(2001, 1, 1, tzinfo=UTC) + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ")


def records(events):
    cash = D(8)
    sales, reviews, picks = {}, {}, {}
    for h, symbol, result in events:
        t = stamp(h)
        picks[t] = symbol
        status = result if result in ("blank", "busy", "close", "open") else "bought"
        reviews[t] = dict(symbol=symbol, status=status)
        if status == "bought":
            cash += D(result)
            sales[t] = dict(symbol=symbol, entry=stamp(h+1), exit=stamp(h+25), reason="time",
                            units="1", buy=".499", sell=D(".501")+D(result), cap=".62",
                            debit=".50", credit=D(".50")+D(result), settled=cash,
                            net=result, gross=D(".002")+D(result))
    return sales, reviews, picks


def example():
    old, before, left = records([
        (0, "BTC", ".02"), (30, "ZEC", ".03"), (60, "SOL", "-.04"),
        (66, "TAO", "busy"), (90, "BNB", ".02"), (120, "SOL", "close"),
        (150, "TAO", "-.03"), (180, "", "blank"), (186, "ZEC", ".02"), (216, "ZEC", "-.01")])
    new, after, right = records([
        (0, "BTC", ".02"), (30, "ETH", "-.02"), (60, "", "blank"),
        (66, "TAO", ".01"), (90, "XRP", "busy"), (120, "ETH", ".04"),
        (150, "ETH", "open"), (180, "BNB", ".03"), (186, "", "blank"), (216, "ZEC", "-.01")])
    return old, new, before, after, left, right


class Checks(unittest.TestCase):
    def test_signed_change(self):
        result, detail, old, new = compare(*example())
        self.assertEqual(result, [2, 0, 1, D("-.05"), 4, D(".03"), 3, D(".08"),
                                  D(".06"), D("-.05"), D(".11")])
        self.assertEqual(old["cash"], D("8.01"))
        self.assertEqual(new["cash"], D("8.07"))
        self.assertEqual(new["no_best"], D("8.03"))
        self.assertEqual(new["no_asset"], D("8.04"))
        self.assertEqual(old["no_zec"], D("7.97"))
        self.assertEqual(new["no_zec"], D("8.08"))

    def test_competing_reasons(self):
        _, detail, _, _ = compare(*example())
        self.assertIn(["removed", "busy", 1, 0, 1, D("-.02")], detail)
        self.assertIn(["added", "busy", 1, 1, 0, D(".01")], detail)
        self.assertIn(["added", "close", 1, 0, 1, D(".04")], detail)
        self.assertIn(["removed", "open", 1, 0, 1, D(".03")], detail)
        # The blank at hour 186 is checked before the existing holding.
        self.assertIn(["removed", "blank", 2, 0, 0, D(".02")], detail)

    def test_tie_and_losing_book(self):
        result = totals(records([(0, "ZEC", ".04"), (30, "BTC", ".04")])[0])
        self.assertEqual(result["top"], "BTC")
        self.assertEqual(result["no_asset"], D("8.04"))
        result = totals(records([(0, "ZEC", "-.02")])[0])
        self.assertEqual((result["top"], result["no_asset"], result["no_best"]), ("", D("7.98"), D("7.98")))

    def test_exit_hour_inclusive(self):
        books = example()
        pos = books[1][stamp(66)]
        pos.update(exit=stamp(90), reason="stop")
        compare(*books)
        pos.update(exit=stamp(89))
        with self.assertRaises(AssertionError):
            compare(*books)

    def test_nonidentical_common_lot(self):
        books = example()
        books[1][stamp(216)]["units"] = ".99"
        with self.assertRaises(AssertionError):
            compare(*books)

    def test_settlement_disagrees(self):
        books = example()
        books[0][stamp(0)]["settled"] = "8.021"
        with self.assertRaises(AssertionError):
            compare(*books)


if __name__ == "__main__":
    unittest.main(verbosity=2)
