"""Negative tests use in-memory changes. Published source files stay untouched."""
import unittest

if __package__:
    from .audit import audit, sources
else:
    from audit import audit, sources


class ReviewChecks(unittest.TestCase):
    def setUp(self):
        self.inputs = sources()
        routes, self.joint, self.a, self.b = self.inputs
        self.aligned = routes[1]["intersection"]["groups"]["aligned"]

    def test_actual_overlap_and_uncertainty(self):
        result = audit(*self.inputs)
        self.assertEqual([r["shared_mints"] for r in result.values()], [12, 10])
        for r in result.values():
            lo, hi = r["aligned_minus_comparison_outer_bounds_pp"]
            self.assertLess(lo, 0)
            self.assertGreater(hi, 0)

    def test_boundary(self):
        self.b["begin"] -= 1
        self.assertRaisesRegex(ValueError, "noncontiguous", audit, *self.inputs)

    def test_duplicate(self):
        self.a["issues"]["duplicate"] -= 1
        self.assertRaisesRegex(ValueError, "duplicate", audit, *self.inputs)

    def test_failed_cooldown(self):
        self.aligned["episodes"]["skipped"] -= 1
        self.assertRaisesRegex(ValueError, "repeats", audit, *self.inputs)

    def test_missing_followup(self):
        self.aligned["episodes"]["price"]["seen"] += 1
        self.assertRaisesRegex(ValueError, "lost follow-ups", audit, *self.inputs)

    def test_incorrectly_associated_quote(self):
        complete = self.joint["cohorts"]["aligned"]["groups"]["complete"]
        complete["known"] += 1
        self.assertRaisesRegex(ValueError, "joint known", audit, *self.inputs)

    def test_signal_order(self):
        sig = self.aligned["route"]["signals"]
        sig["0011"], sig["1101"] = sig["1101"], sig["0011"]
        self.assertRaisesRegex(ValueError, "signal order", audit, *self.inputs)


if __name__ == "__main__":
    unittest.main()
