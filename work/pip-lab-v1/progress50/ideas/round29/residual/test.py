"""Purely invented ledgers. Import the calculator without invoking its file reader."""
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from attribute import compare


def example():
    old = {0: "ZEC", 6: "BNB", 30: "BTC", 36: "ZEC", 66: "ETH", 96: "ZEC", 126: "BTC"}
    shared = {t: "" if t in (0, 126) else coin for t, coin in old.items()}

    def ledger(picks, net):
        sales, reviews = {}, {}
        for t, symbol in picks.items():
            status = "blank" if not symbol else "bought" if t in net else "busy"
            reviews[t] = dict(symbol=symbol, status=status)
            if t in net:
                sales[t] = dict(symbol=symbol, entry=t+1, exit=t+25, net=net[t],
                                debit=".50", credit=D(".50") + D(net[t]))
        return sales, reviews

    a, ra = ledger(old, {0: ".10", 30: "-.03", 66: ".01", 96: ".02", 126: "-.04"})
    b, rb = ledger(shared, {6: ".05", 36: "-.07", 66: ".01", 96: ".02"})
    return a, b, ra, rb, old, shared


class Checks(unittest.TestCase):
    def test_contributions(self):
        result, g = compare(*example())
        self.assertEqual(result, [2, D(".12"), 3, D("-.06"), D("7.94"), D("8.06"),
                                  2, D("-.05"), 2, D(".06"), D("8.06"), D("8.01"),
                                  D("-.17"), D(".12"), D("-.05")])
        self.assertEqual(g["ZEC"]["filtered"], [D("-.10")])
        self.assertEqual(g["other"]["filtered"], [D(".04")])
        self.assertEqual(g["other"]["displaced"], [D(".03")])
        self.assertEqual(g["other"]["added"], [D(".05")])
        self.assertEqual(g["ZEC"]["added"], [D("-.07")])

    def test_exit_boundary(self):
        books = example()
        books[1][6]["exit"] = 30
        compare(*books)
        books[1][6]["exit"] = 29
        with self.assertRaises(AssertionError):
            compare(*books)

    def test_reject_inconsistent_sale(self):
        books = example()
        books[0][0]["net"] = ".099"
        with self.assertRaises(AssertionError):
            compare(*books)

    def test_reject_substitution(self):
        books = example()
        books[5][0] = "BTC"
        with self.assertRaises(AssertionError):
            compare(*books)


if __name__ == "__main__":
    unittest.main(verbosity=2)
