"""Published metadata checks only. Use Python 3.12 -B -I -S test_replay.py."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("replay_counts37", Path(__file__).with_name("replay.py"))
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)


class PublishedCounts(unittest.TestCase):
    def test_fee_and_start_grid(self):
        facts = replay.proof()
        self.assertEqual(facts["fee_micro_usd_per_side"], [0, 200, 310, 3100])
        self.assertEqual(facts["accounts"], 25 * 4 * 2)
        self.assertEqual(facts["unseen_replications_from_these_accounts"], 0)

    def test_nested_clock(self):
        calendar = replay.proof()["calendar"]
        self.assertEqual(calendar["distinct_dates"], 514)
        self.assertEqual(calendar["restart_dates"], 149)
        self.assertEqual(calendar["decision_instants"], 2056)
        self.assertEqual((calendar["restart_added_dates"], calendar["fee_added_dates"]), (0, 0))

    def test_retry_count_is_not_additive(self):
        retry = replay.proof()["retry"]
        self.assertEqual((retry["count_if_added"], retry["distinct_accounts"]), (16, 8))
        self.assertEqual(retry["additional_observation_dates"], 0)

    def test_changed_inputs_withhold_same_account_claim(self):
        failed = replay._read("evidence/calculator/OriginalChecks-v1-failed.json")
        fixed = replay._read("evidence/calculator/OriginalChecks.json")
        for key in ("accounts_sha256", "nominations_sha256", "reference_sha256", "nominations_per_rule"):
            self.assertRaises(ValueError, replay._retry, failed, dict(fixed, **{key:None}))

    def test_same_choices_only_two_costs_have_results(self):
        lookup = replay.proof()["catalog_example"]
        self.assertEqual(lookup["compare_terms_before_reuse"], [0, 200])
        self.assertEqual(lookup["picks_only"], [310, 3100])
        self.assertEqual(lookup["new_observation_dates"], 0)

    def test_changed_receipts_fail_closed(self):
        read = Path.read_bytes
        for name in replay.SOURCES:
            target = replay.ROOT / name
            with patch.object(Path, "read_bytes", lambda p: read(p) + (b" " if p == target else b"")):
                self.assertRaisesRegex(ValueError, "Review changed source", replay.proof)

    def test_only_reviewed_metadata_and_no_mutable_state(self):
        read, visited = Path.read_bytes, set()
        def record(path):
            name = path.relative_to(replay.ROOT).as_posix()
            self.assertIn(name, replay.SOURCES)
            self.assertIn(path.suffix, (".md", ".json"))
            visited.add(name)
            return read(path)
        with patch.object(Path, "read_bytes", record):
            evidence = replay.proof()
        self.assertEqual(visited, replay.SOURCES.keys())
        snapshot = json.loads(json.dumps(evidence, allow_nan=False))
        evidence["calendar"].clear()
        self.assertEqual(replay.proof(), snapshot)


if __name__ == "__main__":
    unittest.main()
