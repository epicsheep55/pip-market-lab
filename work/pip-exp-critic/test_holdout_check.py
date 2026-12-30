"""Independent archive regression tests and synthetic edge cases."""
from decimal import Decimal as D
from pathlib import Path
import json
import unittest

import holdout_check as h

ARCHIVE = Path(__file__).resolve().parents[2] / "outputs" / "Pip-Research-Lab" / "sample"


class RobustnessTests(unittest.TestCase):
    def test_global_overlap_time_order_and_boundary(self):
        events = [dict(cycle=i, at=t, mint=mint)
                  for i, t, mint in [(3, 1000, "A"), (1, 100, "A"), (2, 999, "B")]]
        self.assertEqual([r["cycle"] for r in h.first(events)], [1, 3])
        self.assertEqual([r["cycle"] for r in h.first(events, per_mint=True)], [1, 2, 3])

    def test_oracle_cannot_restore_a_gate(self):
        yes = set(h.REQUIRED) | {"VOLUME_ANALYST"}
        self.assertTrue(h.eligible({"yes": list(yes)}))
        for gate in h.REQUIRED:
            self.assertFalse(h.eligible({"yes": list(yes - {gate} | h.REMOVED)}))
        self.assertFalse(h.eligible({"yes": list(h.REQUIRED | h.REMOVED)}))
        with self.assertRaises(ValueError):
            h.eligible({"yes": [*yes, "RUG_GUARD"]})

    def test_break_even_and_missing_values(self):
        row = dict(amount=D("0.82"), entry_quote_raw=820000, return_quote_raw=800000,
                   price=D(1), fee=D("0.0031"))
        self.assertEqual(h.modeled_change(row, D("1.03275")), D(0))
        self.assertIsNone(h.modeled_change(row, None))
        with self.assertRaises(ValueError):
            h.modeled_change(row | dict(amount=D("0.72")), D(1))

    def test_sign_tail_ties_and_comparisons(self):
        s = h.sign_diagnostic([10, 2, 1, 1, 100, 0], tests=3)
        self.assertEqual((s["blocks"], s["non_tied"], s["wins"]), (6, 5, 5))
        self.assertEqual(s["sign_p"], 1 / 32)
        self.assertEqual(s["adjusted_p"], 3 / 32)
        self.assertEqual(s["excluding_best_micro"], 14)
        self.assertEqual(s["min_all_positive_blocks"], 6)
        self.assertEqual(h.sign_diagnostic([-100, 1, 1, 1, 1])["sign_p"], 6 / 32)
        self.assertIsNone(h.sign_diagnostic([0, 0])["sign_p"])
        self.assertIsNone(h.sign_diagnostic([])["sign_p"])
        with self.assertRaises(ValueError):
            h.sign_diagnostic([1, None])
        with self.assertRaises(ValueError):
            h.sign_diagnostic([1], tests=0)

    def test_exact_exit_and_mismatch(self):
        row = next(r for r in h.read(ARCHIVE / "later.json") if r["cycle"] == 2162)
        journal = [json.loads(s, parse_float=D) for s in
                   (ARCHIVE / "prospective-01.jsonl").read_text(encoding="utf8").splitlines()]
        start, no_route, mark = journal[1:4]
        self.assertIsNone(h.public_exit(row, start, no_route))
        self.assertEqual(h.public_exit(row, start, mark), D("-0.023845"))
        for change in (dict(input_raw=1), dict(at=mark["at"]+60), dict(mint="wrong")):
            with self.assertRaises(ValueError):
                h.public_exit(row, start, mark | change)
        with self.assertRaises(ValueError):
            h.public_exit(row, start | dict(usdc=720000), mark)

    def test_archive_reproduction(self):
        s = h.audit(ARCHIVE)
        self.assertEqual(s["risk_cleared"]["reviews"], 33)
        self.assertEqual(s["risk_cleared"]["available"], 32)
        self.assertEqual(s["positive_15m_reviews"], [820])
        self.assertEqual(s["original_8_immature"], [2106])
        self.assertEqual(len(s["original_8_per_mint"]), 6)
        self.assertEqual(len(s["original_8_global"]), 5)
        self.assertEqual(s["global_review_ids"], [777, 902, 1182, 1964, 2080, 2127, 2162])
        self.assertEqual(s["retained_gate_15m"]["available"], 19)
        self.assertEqual(s["retained_gate_15m"]["positive"], 0)
        self.assertAlmostEqual(s["retained_gate_15m"]["best_pct"], -0.8420466316875606)
        self.assertEqual(s["complete_15m_paths"], 14)
        self.assertEqual((s["marked_minutes"], s["missing_minutes"]), (279, 6))
        self.assertEqual([(r["review"], r["minute"]) for r in s["positive_minute_marks"]],
                         [(2162, 4), (2162, 5)])
        self.assertEqual([r["net_before_deposits_usdc"] for r in s["public_checks"]],
                         [None, -0.023845, None, None])


if __name__ == "__main__":
    unittest.main()
