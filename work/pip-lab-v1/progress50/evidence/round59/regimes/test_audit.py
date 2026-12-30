"""Only exercise the parent replay against its invented fixture."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest


audit = run_path(str(Path(__file__).with_name("audit.py")))


class FictionalPrefixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state, cls.case, cls.events = audit["_inputs"]()

    def probe(self, *groups):
        counts = dict.fromkeys(groups, 0)
        for name, case, sequence, expected in audit["_challenges"](self.state, self.case, self.events):
            if name not in counts:
                continue
            with self.subTest(group=name, position=counts[name]):
                result = audit["_verify"](self.state["replay"], case, sequence, expected, name)
                self.assertEqual(result["hypothetical"], expected)
                self.assertIs(result["live_authority"], False)
            counts[name] += 1
        return counts

    def test_prefixes_and_dropped_events(self):
        self.assertEqual(self.probe("prefix", "drop"), dict(prefix=4, drop=3))

    def test_all_reorders_and_duplicate_substitutions(self):
        self.assertEqual(self.probe("reorder", "substitute"), dict(reorder=5, substitute=6))

    def test_all_stage_pairs_reject_shared_author(self):
        self.assertEqual(len({event["author"] for event in self.events}), 3)
        self.assertEqual(self.probe("same_author"), dict(same_author=3))

    def test_one_common_review_instant(self):
        self.assertEqual({e["reviewed_at"] for e in self.events}, {self.case["review"]})
        self.assertEqual(self.probe("earlier", "future", "stale"), dict(earlier=3, future=3, stale=3))

    def test_unrelated_digest(self):
        self.assertEqual(self.probe("wrong_digest"), dict(wrong_digest=3))

    def test_suffix_cannot_repair_gap_or_create_a_fifth_stage(self):
        self.assertEqual(self.probe("invalid_suffix", "extra"), dict(invalid_suffix=12, extra=3))

    def test_replay_cannot_reuse_other_fictional_case(self):
        self.assertEqual(self.probe("second_case", "cross_case"), dict(second_case=1, cross_case=4))

    def test_valid_attempt_cannot_raise_a_shorter_later_result(self):
        replay = self.state["replay"]
        saved = deepcopy((self.case, self.events))
        for n in (3, 2, 0, 3, 1, 0):
            audit["_verify"](replay, self.case, self.events[:n], 1 + n, "independent invocation")
        self.assertEqual((self.case, self.events), saved)

    def test_summary_boundary(self):
        result = audit["proof"]()
        self.assertEqual(result["cases"], 53)
        self.assertEqual((result["official"], result["verified_trades"]), (1, 0))
        self.assertIs(result["live_authority"], False)


if __name__ == "__main__":
    unittest.main()
