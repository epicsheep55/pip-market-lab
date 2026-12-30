"""Use retained summaries only. Fault probes modify in-memory copies."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
import unittest


audit = run_path(str(Path(__file__).with_name("audit.py")))


class HistoricalExclusion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = audit["_read"]()
        cls.report = audit["proof"]()

    def test_exact_summary_scope(self):
        self.assertEqual(set(self.docs), {
            "evidence/round37/Status.json", "evidence/round39/Evidence.json",
            "evidence/round39/Comparison.json", "evidence/round41/Evidence.json",
            "evidence/round41/Comparison.json"})
        self.assertEqual(self.report, json.loads(json.dumps(audit["proof"](), allow_nan=False)))

    def test_dates_and_restart_overlap(self):
        self.assertEqual(self.report["dates_utc"], dict(full_start="2025-08-01",
                         restart_start="2026-08-01", end_exclusive="2026-12-01",
                         full_days=487, restart_days=122, shared_days=122, new_days=0))

    def test_duplicate_rows_stay_separate(self):
        daily = self.report["daily"]
        self.assertEqual(daily["full_sale_rows"], 809)
        self.assertEqual(daily["restart_sale_rows"], 140)
        self.assertEqual(daily["duplicate_restart_rows"], daily["restart_sale_rows"])
        self.assertEqual(daily["full_cases_with_100_sales"], 4)
        self.assertEqual(daily["restart_cases_with_100_sales"], 0)

    def test_case_totals_and_denominators(self):
        ideas = self.report["ideas"]
        self.assertEqual(ideas["cases_per_window"], 24)
        self.assertEqual(ideas["trials"], 6)
        self.assertEqual(ideas["repeated_control_uses"], 40)
        self.assertEqual(ideas["full_cases_above_cash"], 18)
        self.assertEqual(ideas["full_cases_with_100_sales"], 20)
        self.assertEqual(ideas["restart_cases_with_100_sales"], 0)

    def test_positive_replay_does_not_advance_target(self):
        self.assertEqual(self.report["daily"]["full_cases_above_cash"], 4)
        self.assertTrue(self.report["excluded"])
        self.assertEqual((self.report["fresh_trades"], self.report["fresh_target"]), (0, 100))
        self.assertIs(self.report["live_authority"], False)

    def test_relabelled_historical_credit_is_rejected(self):
        for name, item in self.docs.items():
            if "fresh_trades" in item:
                changed = deepcopy(self.docs)
                changed[name]["fresh_trades"] = self.report["daily"]["restart_sale_rows"]
                with self.subTest(name=name), self.assertRaises(ValueError):
                    audit["_verify"](changed)

    def test_conflicting_calendar_is_rejected(self):
        changed = deepcopy(self.docs)
        changed["evidence/round39/Evidence.json"]["periods"]["restart"]["days"] -= 1
        with self.assertRaises(ValueError):
            audit["_verify"](changed)

    def test_changed_overlap_is_rejected(self):
        changed = deepcopy(self.docs)
        changed["evidence/round41/Evidence.json"]["months"]["pairs"][1]["economic_duplicates"] -= 1
        with self.assertRaises(ValueError):
            audit["_verify"](changed)

    def test_sale_row_cannot_replace_case_count(self):
        changed = deepcopy(self.docs)
        changed["evidence/round39/Comparison.json"]["31"]["full"]["sales"] = 100
        with self.assertRaises(ValueError):
            audit["_verify"](changed)


if __name__ == "__main__":
    unittest.main()
