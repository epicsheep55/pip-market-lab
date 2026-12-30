import unittest
from decimal import Decimal as D

from model import compare, example, illustrate, marginal_size, FEE_CAP


class CostExample(unittest.TestCase):
    def setUp(self):
        self.sol = D("60.16")
        self.rate = D(".9999")
        self.view = example(D("8"), self.sol)

    def test_fixed_public_illustration(self):
        m = illustrate()
        self.assertEqual(m["amount"], 420043)
        self.assertEqual(m["minimum_back"], 407600)
        self.assertTrue(m["one"]["possible"])
        self.assertFalse(m["two"]["possible"])
        self.assertIn("15%", m["two"]["reason"])
        self.assertEqual(m["one"]["floor"], 373669)
        self.assertEqual(m["two"]["floor"], 695436)
        self.assertEqual(m["two"]["up_front"] - m["one"]["up_front"], m["no_bridge_saving"])
        self.assertEqual(m["priority"], D(".00096256"))
        self.assertEqual(m["no_bridge_saving"], D(".045389216"))
        self.assertEqual(m["one"]["initial_mark"], m["two"]["initial_mark"])
        self.assertEqual(round(m["one"]["resale_gap_pct"], 3), D("4.404"))

    def test_exact_strict_floor_across_quotes(self):
        for rate in (D(".995"), D(".9999"), D("1"), D("1.005")):
            for fee in (5000, 21000, FEE_CAP):
                for deposit in (754475, 767350, 754475 * 2, 754475 + 767350):
                    with self.subTest(rate=rate, fee=fee, deposit=deposit):
                        raw = marginal_size(rate, self.sol, deposit, fee)
                        def headroom(x):
                            ceiling = D(".97") * min(rate, D(1)) * x / 10**6 - self.sol * FEE_CAP / 10**9
                            basis = max(rate, D(1)) * x / 10**6 + self.sol * (deposit + fee) / 10**9
                            return ceiling - D(".85") * basis
                        self.assertGreater(headroom(raw), 0)
                        self.assertLessEqual(headroom(raw - 1), 0)

    def test_no_resale_or_equity_override(self):
        result = compare(self.view, self.rate, 420043, 402000, 767350)
        self.assertFalse(result["possible"])
        self.assertIn("95%", result["reason"])
        result = compare(example(D("4.5"), self.sol), self.rate, 420043, 407600, 767350)
        self.assertIn("size limits", result["reason"])

    def test_even_a_minimal_buy_fee_cannot_fix_two_deposits(self):
        result = compare(self.view, self.rate, 420043, 420043, 767350 + 754475, fee=1)
        self.assertFalse(result["possible"])
        self.assertIn("15%", result["reason"])

    def test_no_fake_rebate_or_invalid_conversion(self):
        for fee, rent, rate in ((0, 0, self.rate), (1, -1, self.rate), (50000, 0, D("1.5"))):
            with self.assertRaises(ValueError):
                compare(self.view, rate, 420043, 407600, rent, fee=fee)

    def test_marginal_rate_can_change_result(self):
        result = compare(example(D("8"), D("70")), self.rate, 420043, 407600, 767350)
        self.assertFalse(result["possible"])
        self.assertIn("15%", result["reason"])


if __name__ == "__main__":
    unittest.main()
