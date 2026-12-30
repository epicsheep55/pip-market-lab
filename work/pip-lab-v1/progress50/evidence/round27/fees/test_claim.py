"""Synthetic tests. Run with Python 3.12 -B -I -S test_claim.py."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "round25")]
from common import digest, example_row
from fees import claim, proof


def lot(amount=117999, status="closed"):
    row = example_row()
    if status == "open":
        row.update(status=status, exit=None, exit_ref=None, after=row["after_entry"], reason="unpriced")
    receipts = proof.examples(row)
    costs = receipts.pop(row["costs_ref"])
    item = costs["items"]["refundable_setup"]
    item.update(amount=amount, source=digest("synthetic setup deposit"))
    row["costs_ref"] = digest(costs)
    receipts[row["costs_ref"]] = costs
    if status == "closed":
        review = receipts.pop(row["review_ref"])
        review.update(costs_ref=row["costs_ref"], record=digest({k: v for k, v in row.items() if k != "review_ref"}))
        row["review_ref"] = digest(review)
        receipts[row["review_ref"]] = review
    return row, receipts


def example(row, amount=117999, due=None):
    return dict(trade_id=row["id"], refundable_setup=amount, due_at=due)


class ClaimTests(unittest.TestCase):
    def test_zero_requires_empty_list(self):
        for state in ("open", "closed"):
            row, receipts = lot(0, state)
            self.assertEqual(claim.validate(row, receipts, []), 0)
            for bad in (None, {}, (), [{}]):
                self.assertRaises(ValueError, claim.validate, row, receipts, bad)

    def test_positive_deposit_always_requires_claim(self):
        for state in ("open", "closed"):
            row, receipts = lot(117999, state)
            self.assertRaises(ValueError, claim.validate, row, receipts, [])

    def test_unknown_is_not_zero(self):
        for amount in (False, True, -1, 0.0, None, "0"):
            row, receipts = lot(amount)
            self.assertRaises(ValueError, claim.validate, row, receipts, [])

    def test_only_funded_lots(self):
        for row in (None, {}, {"status": "missed", "costs_ref": None, "review_ref": None}):
            self.assertRaises(ValueError, claim.validate, row, {}, [])

    def test_missing_and_changed_original(self):
        row, receipts = lot(0)
        self.assertRaises(ValueError, claim.validate, row, {}, [])
        self.assertRaises(ValueError, claim.validate, dict(row, id="other"), receipts, [])
        receipts[row["costs_ref"]]["items"]["refundable_setup"]["source"] = digest("different")
        self.assertRaises(ValueError, claim.validate, row, receipts, [])

    def test_unknown_due_preserved_without_mutation(self):
        for status in ("open", "closed"):
            row, receipts = lot(status=status)
            args = row, receipts, [example(row)]
            before = deepcopy(args)
            self.assertEqual(claim.validate(*args), 117999)
            self.assertEqual(args, before)

    def test_no_duplicate_claims_or_wrong_lot(self):
        row, receipts = lot()
        original = example(row)
        for bad in ([original, original.copy()], [dict(original, trade_id="other")], [None]):
            self.assertRaises(ValueError, claim.validate, row, receipts, bad)

    def test_strict_claim_fields(self):
        row, receipts = lot()
        original = example(row)
        for k in original:
            bad = original.copy()
            del bad[k]
            self.assertRaises(ValueError, claim.validate, row, receipts, [bad])
        self.assertRaises(ValueError, claim.validate, row, receipts, [dict(original, paid=True)])

    def test_amount_exact_integer(self):
        row, receipts = lot(1)
        self.assertEqual(claim.validate(row, receipts, [example(row, 1)]), 1)
        for amount in (True, 1.0, -1, 0, 2, None, "1"):
            self.assertRaises(ValueError, claim.validate, row, receipts, [example(row, amount)])

    def test_open_cannot_have_due_date(self):
        row, receipts = lot(status="open")
        self.assertRaises(ValueError, claim.validate, row, receipts, [example(row, due="2026-02-01T00:00:00Z")])

    def test_sale_second_or_future_due(self):
        row, receipts = lot()
        for due in (row["exit"], "2026-01-02T01:00:01Z", "2028-02-29T11:00:00Z"):
            self.assertEqual(claim.validate(row, receipts, [example(row, due=due)]), 117999)

    def test_one_second_before_sale_rejected(self):
        row, receipts = lot()
        self.assertRaises(ValueError, claim.validate, row, receipts, [example(row, due="2026-01-02T00:59:59Z")])

    def test_canonical_utc_only(self):
        row, receipts = lot()
        for due in ("2026-02-29T01:00:00Z", "2026-01-02 01:00:00Z", "2026-01-02T01:00:00+00:00",
                    "2026-01-02T01:00:00.000Z", "2026-01-03T00:00:60Z", "2026-01-03T00:00:00z",
                    "2026-01-02T01:00:00Z\n", "", 0, False, []):
            self.assertRaises(ValueError, claim.validate, row, receipts, [example(row, due=due)])


if __name__ == "__main__":
    unittest.main()
