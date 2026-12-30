"""Small mutations of the fixed historical rows. Run with Python 3.12 -B."""
import csv
import json
from pathlib import Path
import sys
import unittest

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
from module import check


def load(name):
    with (here.parents[2] / "source" / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


class HistoricalIdentity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = [load(n) for n in ("Accounts.csv", "Sales.csv", "Reviews.csv")]

    def reject(self, table, rows):
        inputs = self.tables.copy()
        inputs[table] = rows
        result = check(*inputs)
        self.assertFalse(result["passed"])
        self.assertEqual(result["fresh"], 0)
        self.assertNotIn("all", result)

    def test_fixed_history(self):
        result = json.loads(json.dumps(check(*self.tables)))
        self.assertTrue(result["passed"])
        self.assertEqual(result["checked"], 42176)
        self.assertEqual(result["fresh"], 0)
        stats = result["all"]
        self.assertEqual((stats["calendar_slots"], stats["nominated_slots"]), (1948, 923))
        self.assertEqual((stats["distinct_picks"], stats["repeated_picks"]), (929, 16647))
        self.assertEqual((stats["distinct_sold"], stats["repeated_sold"]), (246, 2922))
        self.assertEqual(len(result["groups"]), 4)
        for group, item in result["groups"].items():
            self.assertEqual(item["accounts"], 8)
            self.assertEqual((item["calendar_slots"], item["distinct_picks"], item["distinct_sold"]),
                             (1948, 929, 246) if group.startswith("full") else (488, 222, 43))

    def test_duplicate_account(self):
        a = self.tables[0]
        self.reject(0, [a[0], *a[:-1]])

    def test_duplicate_sale(self):
        s = self.tables[1]
        self.reject(1, [s[0], *s[:-1]])

    def test_duplicate_review(self):
        r = self.tables[2]
        self.reject(2, [r[0], *r[:-1]])

    def test_incomplete_history(self):
        self.reject(2, self.tables[2][:-1])

    def test_relabel_history_as_fresh(self):
        a = self.tables[0]
        self.reject(0, [dict(a[0], window="fresh"), *a[1:]])

    def test_add_claim_to_pinned_schema(self):
        s = self.tables[1]
        self.reject(1, [dict(s[0], fresh="1"), *s[1:]])

    def test_synthetic_origin(self):
        r = self.tables[2]
        self.reject(2, [dict(r[0], used="synthetic"), *r[1:]])

    def test_shift_review(self):
        r = self.tables[2]
        self.reject(2, [dict(r[0], decision="2026-12-01T00:00Z"), *r[1:]])

    def test_shift_sale(self):
        s = self.tables[1]
        self.reject(1, [dict(s[0], exit="2026-12-01T00:00Z"), *s[1:]])


if __name__ == "__main__":
    unittest.main()
