"""Synthetic preflight only. No market, choices or account files."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from attribute49 import choices_and_cash, fixed, overlap, symbols

fixture = Path(fixed.__file__).with_name("test.py")
assert sha256(fixture.read_bytes()).hexdigest() == (
    "0f6e5c08980adbddee064c81ef6a7409e311afc7f94bd289b2b51dc6e1ef029d")
helpers = run_path(str(fixture))
records, stamp = helpers["records"], helpers["stamp"]


class Reconcile(unittest.TestCase):
    def test_common_cash_excluded(self):
        a = records([(0, "BTC", ".01"), (30, "SOL", ".03"), (60, "BNB", "-.01")])[0]
        b = records([(30, "SOL", ".03"), (60, "BNB", "-.01")])[0]
        self.assertNotEqual(a[stamp(30)]["settled"], b[stamp(30)]["settled"])
        self.assertEqual(overlap(a, b, stamp(30)), [3, 2, 2, 2, 0, 0, 3, D(".02"), 0])

    def test_position_crossing_reset(self):
        a = records([(0, "BTC", ".01"), (30, "BTC", ".01")])[0]
        b = records([(6, "ZEC", ".05")])[0]
        self.assertEqual(overlap(a, b, stamp(6)), [2, 1, 1, 0, 1, 1, 3, 0, 1])

    def test_different_lot_cannot_repeat(self):
        a = records([(30, "BTC", ".01")])[0]
        b = records([(30, "BTC", ".01")])[0]
        b[stamp(30)]["units"] = ".9"
        with self.assertRaises(AssertionError):
            overlap(a, b, stamp(30))

    def test_choices_funded_and_winners(self):
        a, ra, pa = records([(0, "BTC", ".01"), (30, "ZEC", ".03"), (60, "", "blank"),
                             (90, "ETH", "close"), (120, "", "blank")])
        b, rb, pb = records([(0, "BTC", ".01"), (30, "ETH", ".02"), (60, "SOL", ".04"),
                             (90, "", "blank"), (120, "", "blank")])
        result, _, first, second = fixed.compare(a, b, ra, rb, pa, pb)
        self.assertEqual(result, [1, 0, 1, D("-.01"), 0, 0, 1, D(".04"), D(".03"), D("-.03"), D(".06")])
        extra = choices_and_cash(pa, pb, a, b, first, second)
        self.assertEqual(extra[:7], [1, 1, 1, 1, 1, 2, 3])
        self.assertEqual(extra[9:], [D(".5"), D(".03"), D(".04"), D(".02"), "ZEC", "SOL", D(".01"), D(".02")])
        self.assertEqual(sum(row[-1] for row in symbols(a, b, result)), D(".03"))

    def test_empty(self):
        self.assertEqual(overlap({}, {}, stamp(0)), [0]*9)


if __name__ == "__main__":
    unittest.main(verbosity=2)
