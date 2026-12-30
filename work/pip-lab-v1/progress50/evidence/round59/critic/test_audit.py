"""Fiction-only boundary checks using the public case and replay interfaces."""
from pathlib import Path
from runpy import run_path
import unittest


audit = run_path(str(Path(__file__).with_name("audit.py")))


class FictionalBoundary(unittest.TestCase):
    def test_independent_reseals_and_cross_path_splices(self):
        self.assertEqual(audit["splice_checks"](), 12)

    def test_incomplete_component_stops_at_its_own_stage(self):
        self.assertEqual(audit["missing_checks"](), 3)

    def test_corruptions_with_original_and_recomputed_events(self):
        self.assertEqual(audit["rejection_checks"](), 92)

    def test_resealing_cannot_claim_real_approval(self):
        case = audit["alternative"]("cost")
        events = audit["seal"](case)
        self.assertEqual(audit["check"](case, events, 4, exact=True), 4)
        for k, v in (("trusted", True), ("official_credit", 1), ("mode", "official")):
            with self.subTest(claim=k):
                false_claim = dict(case, **{k: v})
                try:
                    alternate = audit["seal"](false_claim)
                except ValueError:
                    alternate = events
                self.assertEqual(audit["check"](false_claim, alternate, 1), 1)


if __name__ == "__main__":
    unittest.main()
