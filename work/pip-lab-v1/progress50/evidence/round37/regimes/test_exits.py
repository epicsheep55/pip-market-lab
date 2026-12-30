"""Calendar and chronology checks on previously reviewed plans only."""
from datetime import date, timedelta
import json
from pathlib import Path
from runpy import run_path
import unittest


reader = run_path(str(Path(__file__).with_name("exits.py")))


class StudyChronology(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = reader["proof"]()
        cls.plans = reader["_plans"]()
        cls.bounds = cls.report["calendars_utc_inclusive"]

    def test_sources_are_seven_plans_only(self):
        self.assertEqual(set(self.plans), {"Plan.md", "transfer/Plan.md", "affordable/Plan.md",
                                            "mix/Plan.md", "support/Plan.md", "timing/Plan.md",
                                            "continuation/Plan.md"})

    def test_inclusive_dates(self):
        for name, start, end, expected in (
            ("earlier", "2024-07-08", "2025-07-24", 382),
            ("later", "2025-08-01", "2026-12-27", 514),
            ("restart", "2026-08-01", "2026-12-27", 149),
        ):
            item = self.bounds[name]
            self.assertEqual((item["start"], item["end"]), (start, end))
            self.assertEqual(date.fromisoformat(start) + timedelta(days=expected - 1),
                             date.fromisoformat(end))
            self.assertEqual(item["days"], expected)
            self.assertEqual(item["previously_exposed_days"], expected)

    def test_restart_is_already_in_later_span(self):
        self.assertEqual(self.bounds["restart"]["end"], self.bounds["later"]["end"])
        self.assertGreater(self.bounds["restart"]["start"], self.bounds["later"]["start"])
        self.assertEqual(self.report["restart_days_inside_later"], 149)
        self.assertEqual(self.report["distinct_study_days"], 382 + 514)
        self.assertEqual(self.report["new_decision_dates"], 0)

    def test_warmup_not_counted_as_new_dates(self):
        early_end = date.fromisoformat(self.bounds["earlier"]["end"])
        later_start = date.fromisoformat(self.bounds["later"]["start"])
        self.assertEqual((later_start - early_end).days - 1, 7)
        self.assertIn("July 25–31 warmup", self.plans["transfer/Plan.md"])

    def test_transfer_subset_excludes_december(self):
        self.assertEqual(self.report["direct_archive_comparison_end"], "2026-11-30")
        self.assertEqual(self.report["direct_archive_comparison_days_inside_later"],
                         self.bounds["later"]["days"] - 27)

    def test_selection_preceded_continuation(self):
        self.assertIn("../affordable/Agreement.json", self.plans["mix/Plan.md"])
        self.assertIn("../mix/README.md", self.plans["support/Plan.md"])
        self.assertIn("../support/Agreement.json", self.plans["timing/Plan.md"])
        self.assertIn("../timing/README.md", self.plans["continuation/Plan.md"])
        self.assertIn("nine selectors, tie rule and abstentions stay unchanged",
                      self.plans["continuation/Plan.md"])

    def test_original_exit_and_changed_exit(self):
        self.assertIn("sale after 24 hours or a 15% stop", self.plans["support/Plan.md"])
        change = self.plans["continuation/Plan.md"]
        self.assertIn("at S−1h", change)
        self.assertIn("No cost or booked income on extension", change)
        self.assertIn("still overrides the extension", change)

    def test_deterministic_json(self):
        self.assertEqual(self.report, json.loads(json.dumps(reader["proof"](), allow_nan=False)))


if __name__ == "__main__":
    unittest.main()
