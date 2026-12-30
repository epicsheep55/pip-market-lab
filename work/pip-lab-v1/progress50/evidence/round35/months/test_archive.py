"""Summary-only checks. Mutations below are isolated in memory."""
import json
from pathlib import Path
from runpy import run_path
import unittest

module = run_path(str(Path(__file__).with_name("archive.py")))
reconcile = module["_reconcile"]


class PeriodTest(unittest.TestCase):
    def setUp(self):
        self.data = module["_load"]()

    def test_separate_periods_without_pooled_results(self):
        result = module["proof"]()
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertEqual(set(result), {"date_utc", "discovery", "diagnosis", "impact"})
        self.assertEqual([(result[k]["utc"], result[k]["reviews"]) for k in
                          ("discovery", "diagnosis", "impact")],
                         [("22:22–22:29", 41), ("22:32–22:37", 30), ("22:42–22:52", 56)])
        self.assertIsNone(result["discovery"]["selected_exact50"])
        self.assertEqual(result["diagnosis"]["guard_issues"], {"impact": 10, "wrong_pool": 1})
        self.assertEqual(result["impact"]["unknown_bands"], 44)
        self.assertFalse(any(k.endswith("/Rows.json") for k in module["SOURCES"]))

    def test_no_false_zero_for_absent_selection(self):
        self.data["evidence/round25/Status.json"]["sample"]["selected_exact50"] = False
        with self.assertRaises(ValueError):
            reconcile(self.data)

    def test_wrong_discovery_pin(self):
        self.data["steps/sample/Confirmation.json"]["independent"] = "0" * 64
        with self.assertRaises(ValueError):
            reconcile(self.data)

    def test_overlap_with_prior_window(self):
        key = "execution/round26/Review.md"
        self.data[key] = self.data[key].replace("22:32", "22:28")
        with self.assertRaises(ValueError):
            reconcile(self.data)

    def test_wrong_diagnosis_counts_pin(self):
        self.data["steps/diagnosis/Agreement.json"]["counts"] = self.data["steps/impact/Agreement.json"]["counts"]
        with self.assertRaises(ValueError):
            reconcile(self.data)

    def test_no_cross_period_label_transfers(self):
        self.data["steps/diagnosis/Counts.json"]["guard"]["quote_reasons"] = {"buy": 5, "sale_route": 5, "wrong_pool": 1}
        with self.assertRaises(ValueError):
            reconcile(self.data)

    def test_no_duplicate_markets_by_recheck(self):
        self.data["evidence/round30/Comparison.json"]["groups"]["eligible_50"]["markets"] = 7
        with self.assertRaises(ValueError):
            reconcile(self.data)

    def test_no_lost_unknown_band(self):
        self.data["evidence/round30/Comparison.json"]["groups"]["all_sizes"]["bands"]["unknown"] = 0
        with self.assertRaises(ValueError):
            reconcile(self.data)

    def test_no_permitted_execution(self):
        self.data["steps/impact/Agreement.json"]["execution_permitted"] = True
        with self.assertRaises(ValueError):
            reconcile(self.data)


if __name__ == "__main__":
    unittest.main()
