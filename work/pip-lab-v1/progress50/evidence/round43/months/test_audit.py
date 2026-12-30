"""Verify first-visit visibility using the sealed anonymous projection only."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
import unittest

m = run_path(str(Path(__file__).with_name("audit.py")))


class FirstVisits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = m["_read"]()
        cls.out = m["proof"]()

    def test_same_exposure(self):
        result = self.out
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertEqual((result["observations"], result["cycles"], result["markets"], result["all_at_50"]),
                         (179, 60, 43, 105))
        for name, size, fifty in (("first_market_size", 55, 30), ("first_then_screen", 13, 8),
                                  ("screen_then_first", 14, 8), ("all_screened", 37, 18)):
            view = result[name]
            self.assertEqual((view["count"], view["at_50"], view["usable_i"]), (size, fifty, [132]))

    def test_reconstruct_earliest_by_prefix(self):
        # Distinct pools identify the market in this projection. Check it before
        # using an independent prefix search instead of the production grouping.
        self.assertEqual(len({r["pool"] for r in self.rows}), len({(r["asset"], r["pool"]) for r in self.rows}))
        screened = [r for r in self.rows if r["rug"] and r["migration"]]
        def minimum_indices(rows):
            return [r["i"] for r in rows if not any(
                p["pool"] == r["pool"] and p["principal"] == r["principal"] and p["i"] < r["i"] for p in rows)]
        first = minimum_indices(self.rows)
        self.assertEqual(first, self.out["first_market_size"]["retained_i"])
        self.assertEqual([r["i"] for r in screened if r["i"] in first], self.out["first_then_screen"]["retained_i"])
        self.assertEqual(minimum_indices(screened), self.out["screen_then_first"]["retained_i"])
        self.assertEqual([r["i"] for r in screened], self.out["all_screened"]["retained_i"])

    def test_filter_order_changes_one_other_key(self):
        self.assertEqual(self.out["added_by_screening_first"],
                         [dict(original_i=26, retained_i=49, principal=750000)])
        self.assertFalse(self.rows[49]["quote"])

    def test_market_only_hides_first_target_size(self):
        self.assertFalse(self.out["market_only_keeps_usable"])
        self.assertFalse(self.out["screened_market_only_keeps_usable"])
        self.assertEqual(self.out["earlier_same_size_i"], [])
        self.assertEqual(self.out["later_same_size_i"], [151, 157, 170])
        self.assertEqual((self.out["preceding_reviews"], self.out["preceding_screened"]), (132, 28))
        self.assertEqual([(r["i"], r["principal"]) for r in self.out["target_market_visits"]],
                         [(101, 750000), (132, 500000), (151, 500000), (157, 500000), (167, 820000), (170, 500000)])
        self.assertTrue(all(not self.rows[i]["quote"] for i in (101, 151, 157, 167, 170)))

    def test_order_or_indication_mismatch(self):
        for i, edits in ((132, {"principal": 750000}), (132, {"quote": False}),
                         (0, {"i": 1}), (151, {"quote": True}), (157, {"cycle": 0})):
            rows = deepcopy(self.rows)
            rows[i].update(edits)
            with self.subTest(i=i, edits=edits), self.assertRaises(ValueError):
                m["_audit"](rows)

    def test_no_raw_fields_in_output(self):
        def walk(obj):
            if isinstance(obj, dict):
                self.assertFalse(set(obj) & {"at", "migration_at", "asset", "pool", "cycle"})
                for child in obj.values():
                    walk(child)
            elif isinstance(obj, list):
                for child in obj:
                    walk(child)
        walk(self.out)


if __name__ == "__main__":
    unittest.main()
