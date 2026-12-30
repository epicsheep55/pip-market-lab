"""Price timing, vote and entry checks on fictional data only."""
from dataclasses import replace
import itertools
import unittest

from agents.strength import _price_window, strength
from tests.test_strength_votes import NOW, context, history, token


def ballot(lags, prices, last=1.04):
    c = token(price=last)
    return strength(context(c, history(c, offsets=lags, prices=prices)))


class WindowChoice(unittest.TestCase):
    def test_dead_end_at_most_recent_middle(self):
        v = ballot((990, 391, 331), (1., 1.02, .93))
        self.assertEqual((v["vote"], v["confidence"]), ("YES", 85))
        self.assertIn("16.5 min", v["reason"])

    def test_large_rise_still_rejected(self):
        v = ballot((990, 391, 331), (1., 1.05, 1.07), 1.1226)
        self.assertEqual((v["vote"], v["confidence"]), ("NO", 85))
        self.assertIn("12.26%", v["reason"])

    def test_do_not_try_an_older_middle_to_improve_a_vote(self):
        v = ballot((820, 480, 350), (1., 1.02, 1.07))
        self.assertEqual((v["vote"], v["confidence"]), ("NO", 85))

    def test_do_not_try_an_older_start_to_improve_a_vote(self):
        v = ballot((870, 750, 400), (1., 1.03, 1.02))
        self.assertEqual((v["vote"], v["confidence"]), ("NO", 85))

    def test_invalid_selected_price_cannot_be_skipped(self):
        v = ballot((820, 480, 350), (1., 1.02, None))
        self.assertEqual((v["vote"], v["confidence"]), ("NO", 0))
        self.assertIn("Invalid pool price", v["reason"])

    def test_both_intervals_must_be_in_range(self):
        for lags in ((990, 389, 331), (820, 299, 100), (1210, 610, 609)):
            v = ballot(lags, (1., 1.02, 1.03))
            self.assertEqual((v["vote"], v["confidence"]), ("NO", 0))

    def test_fractional_boundaries(self):
        for gap, ok in ((299.999, False), (300., True), (600., True), (600.001, False)):
            for lags in ((gap + 300., gap), (gap + 300., 300.)):
                self.assertEqual(ballot(lags, (1., 1.02))["vote"] == "YES", ok)

    def test_conflicting_values_at_same_instant_invalidate_evidence(self):
        c = token()
        h = history(c, offsets=(960, 370, 310), prices=(1., 1.02, 1.03))
        dup = replace(h.previous[1], cycle=4, at=NOW-305, price=1.03)
        h = replace(h, previous=(*h.previous, dup))
        self.assertEqual(strength(context(c, h))["confidence"], 0)

    def test_no_current_time_no_vote(self):
        self.assertIsNone(_price_window([0, 300, 600], 900))

    def test_order_independence_and_original_complete_windows(self):
        ages = (1201, 1200, 990, 971, 960, 900, 770, 601, 600, 550,
                391, 331, 300, 299)
        for mask in range(1 << len(ages)):
            points = [NOW - lag for i, lag in enumerate(ages) if (mask >> i) & 1] + [NOW]
            valid = [(m, a) for a, m in itertools.combinations(points, 2)
                     if 300 <= m-a <= 600 and 300 <= NOW-m <= 600]
            chosen = _price_window(points, NOW)
            self.assertEqual(chosen, _price_window(list(reversed(points)), NOW))
            if valid:
                mid, start = max(valid)
                self.assertEqual(chosen, (start, mid, NOW))
            else:
                self.assertIsNone(chosen)
            recent = max((p for p in points if 300 <= NOW-p <= 600), default=None)
            prior = max((p for p in points if recent and 300 <= recent-p <= 600), default=None)
            if prior is not None:
                self.assertEqual(chosen, (prior, recent, NOW))


if __name__ == "__main__":
    unittest.main()
