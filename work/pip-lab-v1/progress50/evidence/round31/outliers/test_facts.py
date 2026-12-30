"""Independent checks on the retained clock comparison."""
import csv
import json
from pathlib import Path
from runpy import run_path
import unittest

subject = run_path(str(Path(__file__).with_name("facts.py")))


class Times(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = subject["proof"]()

    def test_anonymous_timestamps(self):
        self.assertEqual(self.result["diagnosis"], dict(scans=30, migration_timestamps=28,
                         sale_side_labels=None, dated_sale_receipts=0))
        self.assertEqual(self.result["impact"], dict(scans=56, migration_timestamps=50,
                         sale_side_labels=8, dated_sale_receipts=0))

    def test_changed_receipt_schema_withholds_absence_claim(self):
        for extra in (dict(sale_at=12), dict(receipts={"sale":{}}), dict(received_at=10)):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                subject["_clocks"]([dict(at=12, migration_at=11, **extra)])

    def test_independent_intersection_across_recorded_policies(self):
        policies = {"daily": set(), "continuation": set()}
        with (subject["BASE"]/"source/Sales.csv").open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r["window"] == "full" and r["micro"] == "0" and r["execution"] == r["signal"] == "kucoin":
                    policies[r["mode"]].add((r["decision"],r["symbol"],r["entry"],r["exit"]))
        a,b = policies.values()
        common = {t[:3] for t in a} & {t[:3] for t in b}
        same = a & b
        reported = self.result["historical_kucoin_full_base"]
        self.assertEqual((len(common),len(same)),(118,61))
        self.assertEqual(reported["shared_decision_and_entry"],len(common))
        self.assertEqual(reported["different_exit_times"],len(common)-len(same))
        x = reported["first_difference_utc"]
        for mode in policies:
            self.assertIn((x["decision"],x["symbol"],x["entry"],x[mode]),policies[mode])
        self.assertNotEqual(x["daily"],x["continuation"])

    def test_both_clocks_are_needed(self):
        with self.assertRaises(ValueError):
            subject["_clocks"]([dict(at=1, migration_at=2)])

    def test_json_and_frozen_public_paths(self):
        self.assertEqual(json.loads(json.dumps(self.result,allow_nan=False)),self.result)
        self.assertEqual(len(subject["SOURCES"]),7)
        for name in subject["SOURCES"]:
            self.assertTrue((subject["BASE"]/name).resolve().is_relative_to(subject["BASE"]))


if __name__ == "__main__":
    unittest.main()
