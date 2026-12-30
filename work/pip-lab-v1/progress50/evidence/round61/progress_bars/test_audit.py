"""Test settled counts against the frozen inputs and altered in-memory copies."""
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
proof = runpy.run_path(str(HERE / "audit.py"))["proof"]
sales, reviews, accounts, agreement = runpy.run_path(str(HERE.parent / "inputs.py"))["load"]()


def altered(rows, index, **changes):
    updated = rows.copy()
    updated[index] = dict(rows[index], **changes)
    return updated


class Counts(unittest.TestCase):
    def test_every_full_case_and_false_pass(self):
        result = json.loads(json.dumps(proof(sales, reviews, accounts, agreement)))
        self.assertEqual((result["threshold"], result["full_passes"], result["false_passes"]),
                         (100, 0, 4))
        self.assertEqual((result["verified_trades"], result["official_credit"],
                          result["fresh_required"]), (0, 0, 100))
        self.assertIs(result["live_authority"], False)
        self.assertEqual([(r["feed"], r["micro_per_leg"]) for r in result["cases"]],
                         [("kucoin", 0), ("kucoin", 200), ("binance", 0), ("binance", 200)])
        for row in result["cases"]:
            timed, stops, repeats, gap = (84, 7, 14, 9) if row["feed"] == "kucoin" else (83, 6, 16, 11)
            self.assertEqual(row["full"], dict(timed=timed, stops=stops, settled=timed+stops))
            self.assertEqual(row["restart"], dict(timed=repeats, stops=0, settled=repeats))
            self.assertEqual((row["repeated_paths"], row["gap"]), (repeats, gap))
            self.assertEqual(row["invalid_stacked_count"], 105)
            self.assertIs(row["false_pass"], True)
            self.assertIs(row["meets_minimum"], False)

    def test_fixed_minimum(self):
        with patch.dict(proof.__globals__, THRESHOLD=89), self.assertRaisesRegex(ValueError, "minimum"):
            proof(sales, reviews, accounts, agreement)

    def test_no_stacking_or_unsettled_sales(self):
        for change in (dict(sales="105"), dict(stops="0"), dict(unresolved="1"),
                       dict(missing="1"), dict(outstanding_debit="1")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                proof(sales, reviews, altered(accounts, 0, **change), agreement)

    def test_duplicate_or_invalid_close(self):
        for rows in ([sales[0], *sales[:-1]], altered(sales, 0, reason="busy"),
                     altered(sales, 0, reason="stop"), altered(sales, 0, exit="")):
            with self.assertRaises(ValueError):
                proof(rows, reviews, accounts, agreement)

    def test_refused_review_and_duplicate_case(self):
        i = next(i for i, row in enumerate(reviews) if row["status"] == "bought")
        with self.assertRaisesRegex(ValueError, "purchase"):
            proof(sales, altered(reviews, i, status="close"), accounts, agreement)
        with self.assertRaisesRegex(ValueError, "identity"):
            proof(sales, reviews, [accounts[0], *accounts[:-1]], agreement)

    def test_matching_path_includes_exit(self):
        i = next(i for i, row in enumerate(sales) if row["window"] == "restart")
        with self.assertRaisesRegex(ValueError, "unmatched path"):
            proof(altered(sales, i, exit=sales[0]["exit"]), reviews, accounts, agreement)

    def test_no_new_credit(self):
        for change in (dict(new_market_evidence=1), dict(accepted_for_live_use=True),
                       dict(new_quote_pairs=False), dict(passed=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                proof(sales, reviews, accounts, dict(agreement, **change))


if __name__ == "__main__":
    unittest.main()
