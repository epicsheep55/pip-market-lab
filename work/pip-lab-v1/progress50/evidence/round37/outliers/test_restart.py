"""Check historical summary identities. Never open a transaction ledger."""
import json
from pathlib import Path
from runpy import run_path
import unittest

module = run_path(str(Path(__file__).with_name("restart.py")))


class Restart(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = module["proof"]()

    def test_finite_summary_scope(self):
        self.assertEqual(json.loads(json.dumps(self.result, allow_nan=False)), self.result)
        self.assertEqual({p for p in module["SOURCES"] if p.endswith(".csv")},
                         {"source/Accounts.csv", "evidence/round21/Attribution.csv"})

    def test_repeated_calendar_and_sale_rows(self):
        x = self.result["source_study"]
        self.assertEqual((x["full_accounts"],x["restart_accounts"]), (16,16))
        self.assertEqual((x["full_sale_rows"],x["restart_sale_rows"]), (2676,492))
        self.assertEqual(x["distinct_review_slots"],1948)
        self.assertEqual(x["repeated_restart_slots"],488)
        self.assertIsNone(x["distinct_all_sale_events"])
        self.assertEqual(x["fresh_closures"],0)

    def test_same_lot_restart(self):
        x = self.result["kucoin_daily_base"]
        self.assertEqual((x["full"],x["restart"],x["combined_rows"]), (203,35,238))
        self.assertEqual(x["same_decision_asset_entry_exit_units"],35)
        self.assertEqual((x["distinct_events"],x["restart_only"]),(203,0))

    def test_different_exit_terms(self):
        x = self.result["kucoin_full_base_two_exit_policies"]
        self.assertEqual((x["shared_entries"],x["changed_exits"],x["same_exit_time"]),(118,57,61))
        self.assertEqual(x["distinct_decision_asset_entry"],218)
        self.assertEqual(x["distinct_including_exit_time"],218+57)

    def test_different_quantities_at_matched_dates(self):
        x = self.result["daily_base_restart_two_feeds"]
        self.assertEqual((x["shared_entries"],x["same_units_and_exit"],x["different_units"]),(27,24,3))
        self.assertEqual((x["distinct_entries"],x["distinct_including_units"]),(43,46))

    def test_impossible_intersections_fail(self):
        for invalid in (36, -1, True, 35.0):
            with self.subTest(shared=invalid), self.assertRaises(ValueError):
                module["_union"](203,35,invalid)


if __name__ == "__main__":
    unittest.main()
