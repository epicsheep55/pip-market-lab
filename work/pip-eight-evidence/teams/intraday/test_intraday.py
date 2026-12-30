"""Synthetic tests only. No archive access."""
from math import floor
import unittest
from unittest.mock import patch

import intraday as r
from intraday import m


class OpeningRangeTests(unittest.TestCase):
    def setUp(self):
        self.lo = m.stamp("2025-01-01")
        self.hi = self.lo + 2 * m.D
        self.t = self.lo + 12 * m.H
        self.buy = self.t + m.S
        self.end = self.buy + r.HOLD
        self.q = {k: (60, 61, 60, 60, 1000) for k in range(self.lo, self.hi, m.S)}
        for k in range(self.t - m.CH, self.t, m.S):
            self.q[k] = (60, 64, 60, 63, 1500)

    def walk(self, ticks=None, case="primary"):
        with r.twelve_hours():
            return m.path(self.q, ticks or [self.t], self.lo, self.hi, m.CASES[case])

    def test_exact_window_and_no_peek(self):
        expected = r.signal(self.q, self.t)
        self.assertEqual(expected["first_usdc"], 72 * 1000)
        self.assertEqual(expected["second_usdc"], 72 * 1500)
        prior = {k: v for k, v in self.q.items() if k < self.t}
        self.assertEqual(expected, r.signal(prior, self.t))
        with self.assertRaises(ValueError):
            r.signal(self.q, self.t + m.S)

    def test_quartile_and_turnover_boundaries(self):
        k = self.t - m.S
        self.q[k] = (60, 64, 60, 63, 500)
        self.assertIsNotNone(r.signal(self.q, self.t))
        self.q[k] = (60, 64, 60, 63, 499)
        self.assertIsNone(r.signal(self.q, self.t))
        self.q[k] = (60, 64, 60, 62.99, 1500)
        self.assertIsNone(r.signal(self.q, self.t))
        for i in range(self.t - m.CH, self.t, m.S):
            self.q[i] = (60, 64, 60, 63, 1000)
        self.assertIsNone(r.signal(self.q, self.t))

    def test_breakout_strict_and_range_nonzero(self):
        self.q[self.lo] = (60, 63, 60, 60, 1000)
        self.assertIsNone(r.signal(self.q, self.t))
        for i in range(self.t - m.CH, self.t, m.S):
            self.q[i] = (65, 65, 65, 65, 1500)
        self.assertIsNone(r.signal(self.q, self.t))

    def test_delay_duration_and_late_bars(self):
        self.q[self.t] = (20, 150, 10, 80, 1000)
        self.q[self.buy] = (61, 61, 61, 61, 1000)
        self.q[self.end-m.S] = (60, 62, 60, 62, 1000)
        self.q[self.end] = (50, 80, 10, 40, 1000)
        trade = self.walk()["trades"][0]
        self.assertEqual((trade["buy"], trade["entry"]), (self.buy, 61))
        self.assertEqual((trade["sell"], trade["exit"], trade["reason"]), (self.end, 62, "time"))
        self.assertEqual(m.T, 72 * m.H)

    def test_ambiguous_bar_and_target(self):
        self.q[self.buy] = (60, 90, 30, 64, 1000)
        self.assertEqual(self.walk()["trades"][0]["exit"], 30)
        self.q[self.buy] = (60, 90, 60, 64, 1000)
        self.assertEqual(self.walk()["trades"][0]["exit"], 64)
        self.q[self.buy] = (60, 90, 60, 88, 1000)
        self.assertAlmostEqual(self.walk()["trades"][0]["exit"], 70.8)

    def test_embargo_and_single_position(self):
        self.assertEqual(r.calendar(self.q, self.lo, self.hi)[0], 1)
        self.assertEqual(r.calendar(self.q, self.lo, self.lo + m.D)[0], 0)
        path = self.walk([self.t, self.buy, self.end])
        self.assertEqual(path["n"], 1)
        self.assertEqual(path["skipped"]["overlap"], 2)
        with self.assertRaises(ValueError):
            self.walk([self.t + m.D])
        self.assertEqual(m.T, 72 * m.H)

    def test_missing_exit_nulls(self):
        del self.q[self.end - m.S]
        with patch.object(m, "tape", return_value=self.q), patch.object(
            m, "bounds", return_value=(self.lo, self.hi)
        ):
            metrics, detail = r.period("dev")
        self.assertTrue(all(v is None for v in metrics.values()))
        self.assertIn("missing", detail["unresolved"])

    def test_funding_and_rounding(self):
        for case, extra in (("primary", 1), ("stress", 0.99)):
            path = self.walk(case=case)
            a = path["trades"][0]
            self.assertEqual(a["cash_in"], 750_000)
            raw = floor(.75 / 60 * .999 * 1e9)
            returned = floor(raw / 1e9 * 60 * .999 * extra * 1e6)
            self.assertEqual((a["raw"], a["cash_out"]), (raw, returned))
            self.assertAlmostEqual(path["net"], (returned - 750_000)/1e6 - .006)
            self.assertEqual(path["gas"], 9_900_000)
            self.assertEqual(path["no_best"], 0)
            self.assertEqual(path["win"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
