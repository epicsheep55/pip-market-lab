"""Python 3.12 -B -I -S test_audit.py. Test only the five permitted reports."""
from copy import deepcopy
import csv
from decimal import Decimal as D
from io import StringIO
import json
from pathlib import Path
from runpy import run_path
import unittest
from unittest.mock import patch


a = run_path(str(Path(__file__).with_name("audit.py")))


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.rows = list(csv.DictReader(StringIO(a["_read"]("Accounts.csv"))))
        self.agreement = json.loads(a["_read"]("Agreement.json"))

    def test_exact_totals_and_scope(self):
        names = {"Accounts.csv", "Agreement.json", "Plan.md", "Release.json", "Review.md"}
        allowed = {"ideas/round35/" + k for k in names}
        self.assertEqual(set(a["SOURCES"]), allowed)
        read, seen = Path.read_bytes, set()

        def observe(p):
            relative = p.relative_to(a["_ROOT"]).as_posix()
            self.assertIn(relative, allowed)
            seen.add(relative)
            return read(p)

        with patch.object(Path, "read_bytes", observe):
            result = a["proof"]()
        self.assertEqual(seen, allowed)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertEqual(result["round"], 35)
        self.assertEqual(result["full"], dict(cash=4, passive=4, control=0, no_best=3,
                                              no_asset=0, sales=4, extra=2))
        self.assertEqual(result["restart"], dict(cash=0, passive=0, control=1, no_best=0,
                                                 no_asset=0, sales=0, extra=0))
        self.assertIn("overlap", result["review"])

    def test_strict_ties_exact_micro_and_sales_threshold(self):
        flags = a["_flags"]
        self.assertFalse(any(flags(*([D(8)]*5), 99, "200").values()))
        edge = D("8.000000000001")
        self.assertTrue(all(flags(edge, D(8), D(8), edge, edge, 100, "200").values()))
        self.assertFalse(flags(edge, D(8), D(8), edge, edge, 100, "0")["extra"])
        self.assertFalse(flags(edge, edge, edge, edge, edge, 100, "0")["passive"])
        self.assertFalse(flags(edge, edge, edge, edge, edge, 100, "0")["control"])

    def test_duplicate_missing_and_other_size(self):
        for rows in (self.rows[:-1], self.rows + [self.rows[0]],
                     [self.rows[0] | {"micro": "20"}] + self.rows[1:]):
            with self.assertRaises(ValueError):
                a["_counts"](rows, self.agreement)

    def test_missing_debits_and_mismatched_numbers(self):
        for key, bad in (("missing", "1"), ("unresolved", "1"), ("problem", "incomplete"),
                         ("outstanding_debit", "0.01"), ("cash", "8.412681587360"),
                         ("control", "9.009320357119"), ("sales", "270"),
                         ("no_asset", "8.01"), ("no_best", "8"), ("top", "SOL")):
            rows = [self.rows[0] | {key: bad}] + self.rows[1:]
            with self.subTest(key=key), self.assertRaises(ValueError):
                a["_counts"](rows, self.agreement)

    def test_changed_comparisons(self):
        for key, change in (("days", 486), ("hours", 2928), ("delta", "0")):
            copy = deepcopy(self.agreement)
            copy["comparisons"]["full|kucoin|0"][key] = change
            with self.subTest(key=key), self.assertRaises(ValueError):
                a["_counts"](self.rows, copy)
        self.agreement["comparisons"]["restart|binance|0"]["tests"]["above_daily"] = 1
        with self.assertRaises(ValueError):
            a["_counts"](self.rows, self.agreement)

    def test_missing_positive_asset_means_zero_subtraction(self):
        restart = [row for row in self.rows if row["window"] == "restart"]
        self.assertTrue(all(not row["top"] and D(row["cash"]) == D(row["no_asset"])
                            for row in restart))
        self.assertEqual(len(restart), 4)

    def test_reviewer_seals_and_date_scope(self):
        plan, review = a["_read"]("Plan.md"), a["_read"]("Review.md")
        release = json.loads(a["_read"]("Release.json"))
        for key in ("critic/Accounts.csv", "critic/Receipt.json", "critic/Frozen.json",
                    "retest/Receipt.json", "reconcile.py", "Accounts.csv", "Agreement.json"):
            changed = deepcopy(release)
            changed["files"][key] = "0"*64
            with self.subTest(key=key), self.assertRaises(ValueError):
                a["_metadata"](plan, review, changed, self.agreement)
        with self.assertRaises(ValueError):
            a["_metadata"](plan.replace("487 days", "486 days"), review, release, self.agreement)
        with self.assertRaises(ValueError):
            a["_metadata"](plan, review, release | {"overlapping": False}, self.agreement)

    def test_unsealed_file_is_withheld(self):
        with patch.object(Path, "read_bytes", return_value=b"{}"), self.assertRaises(ValueError):
            a["proof"]()


if __name__ == "__main__":
    unittest.main()
