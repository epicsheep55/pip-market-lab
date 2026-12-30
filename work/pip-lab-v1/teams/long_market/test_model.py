"""Purely synthetic boundary cases, plus source protocol tests."""
import unittest
import math

import model as m


class TestModel(unittest.TestCase):
    def test_rounding(self):
        self.assertTrue(m.real_matches(.0951, .03, .0632))
        self.assertFalse(m.real_matches(.0951, .03, .0951))
        self.assertIsNone(m.pct(""))
        with self.assertRaises(ValueError):
            m.pct("1.000%")

    def test_source(self):
        rows, a = m.table()
        self.assertEqual(sorted(rows), list(range(m.FIRST, m.LAST+1)))
        self.assertEqual(a["real_rounding_agreements"], 576)
        self.assertEqual(a["selected_fields"], 1248)

    def test_gap(self):
        rows, skipped = m.enumerate_paths({})
        self.assertEqual(rows, [])
        self.assertEqual(len(skipped), 235)
        self.assertEqual(len(skipped[0]["missing"]), 30)

    def test_zero_net_gain(self):
        result = m.accumulation([1.,1.,1.], 0)
        self.assertEqual(result["growth_end"], 40_000)
        self.assertIsNone(result["first_gain"])
        self.assertEqual(result["growth_losses"], 0)

    def test_cost_on_entry(self):
        a = m.accumulation([2.2], 0)
        b = m.accumulation([2.2], .002)
        self.assertEqual(a["first_gain"], 1)
        self.assertIsNone(b["first_gain"])
        self.assertAlmostEqual(a["growth_end"] - b["growth_end"], 176.)

    def test_drawdown(self):
        r = m.accumulation([.5, 4, .4], 0)
        self.assertAlmostEqual(r["drawdown"], .6)
        self.assertAlmostEqual(r["worst_gain"], -48_000.)
        self.assertEqual(r["growth_losses"], 2)
        self.assertEqual(r["first_gain"], 2)
        self.assertIsNone(r["first_average"])

    def test_streak(self):
        r = m.accumulation([3, 2, 1, 2, 2, 2], 0)
        self.assertEqual(r["first_average"], 1)
        self.assertEqual(r["first_three"], 6)
        self.assertEqual(r["first_160k"], 2)

    def test_spend_before_gain(self):
        r = m.payout(40_000, [4., 1., 1., 1., 1.])
        self.assertEqual((r["zero"], r["full"], r["partial"]), (2, 2, 1))
        self.assertEqual(r["paid"], 120_000)
        self.assertEqual(r["profit"], 120_000)
        self.assertEqual(r["end"], 40_000)

    def test_draw_spends_old_gains(self):
        r = m.payout(1_000_000, [1.]*20)
        self.assertEqual((r["full"], r["floor_kept"], r["capital_kept"]), (20, 1, 0))
        self.assertEqual((r["low_close"], r["end"], r["capacity"]), (40_000, 40_000, 0))
        self.assertIsNone(r["required_capital"])

    def test_final_collapse(self):
        r = m.payout(1_000_000, [1.]*19+[.2])
        self.assertEqual(r["full"], 20)
        self.assertEqual(r["end"], 8_000)
        self.assertFalse(r["floor_kept"])
        self.assertIsNone(r["capacity"])

    def test_preservation_boundary(self):
        r = m.payout(1_248_000, [1.04]*20)
        self.assertAlmostEqual(r["capacity"], 48_000)
        self.assertAlmostEqual(r["required_capital"], 1_248_000)
        self.assertEqual(r["every_year"], 1)
        self.assertAlmostEqual(r["end"], 1_248_000)

    def test_sequence(self):
        a = m.payout(128_000, [2., .75])
        b = m.payout(128_000, [.75, 2.])
        self.assertTrue(a["floor_kept"])
        self.assertFalse(b["floor_kept"])
        self.assertGreater(a["capacity"], b["capacity"])

    def test_no_floor_guarantee(self):
        r = m.payout(88_000, [.5, 3.])
        self.assertEqual(r["full"], 1)
        self.assertEqual(r["zero"], 1)
        self.assertEqual(r["low_close"], 20_000)
        self.assertFalse(r["floor_kept"])

    def test_costs(self):
        row = {s:1 for s in list(m.ASSETS)+["Cash"]}
        for s in m.STRATEGIES:
            self.assertLessEqual(m.net(row, s, "Stress", False), m.net(row, s, "Base", False))
        self.assertAlmostEqual(m.net(row, "Reserve", "Base", False), .9975)
        self.assertAlmostEqual(m.net(row, "Reserve", "Base", True), .996)
        self.assertAlmostEqual(m.net(row, "Gold", "Stress", False), .985)
        self.assertAlmostEqual(m.net(row, "House", "Stress", False), .98)

    def test_ordering(self):
        data = {y:{s:1.1 for s in list(m.ASSETS)+["Cash"]} for y in range(1928,1958)}
        rows, skipped = m.enumerate_paths(data)
        self.assertEqual(len(skipped), 234)
        self.assertEqual(len(rows), len(m.STRATEGIES)*4)
        self.assertTrue(all(row["removed"] in (None, 1928) for row in rows))
        self.assertTrue(all(row["adverse"] in (None, 0) for row in rows))


if __name__ == "__main__":
    unittest.main(verbosity=2)
