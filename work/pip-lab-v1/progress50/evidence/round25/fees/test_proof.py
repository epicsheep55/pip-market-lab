"""Run with Python 3.12 -B -I -S test_proof.py. Synthetic records only."""
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import digest, example_row
from fees.proof import examples, validate


def case(status="closed"):
    row = example_row()
    if status != "closed":
        row.update(status=status, reason="missing", exit=None, exit_ref=None, after=row["after_entry"])
    if status == "missed":
        row.update(entry=None, entry_ref=None, after_entry=row["before"], after=row["before"])
    return row, examples(row)


def replace(row, receipts, key, value):
    row[key] = digest(value)
    receipts[row[key]] = value


class ProofTests(unittest.TestCase):
    def test_closed_loss_read_only(self):
        row, receipts = case()
        old = deepcopy((row, receipts))
        self.assertIsNone(validate(row, receipts))
        self.assertEqual(old, (row, receipts))

    def test_open_entry_only_and_refundable(self):
        row, docs = case("open")
        costs = docs[row["costs_ref"]]
        costs["items"]["setup"]["amount"] = 800
        costs["items"]["refundable_setup"]["amount"] = 300
        replace(row, docs, "costs_ref", costs)
        self.assertIsNone(validate(row, docs))

    def test_missed_needs_neither(self):
        row, docs = case("missed")
        self.assertIsNone(validate(row, docs))
        for key in ("costs_ref", "review_ref"):
            self.assertRaises(ValueError, validate, dict(row, **{key: digest("other")}), docs)

    def test_wrong_state_or_shape(self):
        for row, docs in (({}, {}), (None, {}), (example_row(), None), (dict(example_row(), status="pending"), {})):
            self.assertRaises(ValueError, validate, row, docs)

    def test_missing_receipts(self):
        for status, key in (("closed", "costs_ref"), ("closed", "review_ref"), ("open", "costs_ref")):
            row, docs = case(status)
            del docs[row[key]]
            self.assertRaises(ValueError, validate, row, docs)

    def test_open_cannot_claim_closure(self):
        row, docs = case("open")
        self.assertRaises(ValueError, validate, dict(row, review_ref=digest("review")), docs)
        obj = docs[row["costs_ref"]]
        obj["items"]["exit_fee"] = dict(amount=0, source=digest("exit"))
        replace(row, docs, "costs_ref", obj)
        self.assertRaises(ValueError, validate, row, docs)

    def test_reused_reference(self):
        row, docs = case()
        for key in ("signal_ref", "entry_ref", "exit_ref", "costs_ref"):
            self.assertRaises(ValueError, validate, dict(row, review_ref=row[key]), docs)

    def test_omitted_cost_items(self):
        for name in ("entry_fee", "setup", "refundable_setup", "exit_fee"):
            row, docs = case("closed" if name == "exit_fee" else "open")
            obj = docs[row["costs_ref"]]
            del obj["items"][name]
            replace(row, docs, "costs_ref", obj)
            if name == "exit_fee":
                review = docs[row["review_ref"]]
                review.update(costs_ref=row["costs_ref"], record=digest({k:v for k,v in row.items() if k != "review_ref"}))
                replace(row, docs, "review_ref", review)
            self.assertRaises(ValueError, validate, row, docs)

    def test_unknown_cost_is_not_zero(self):
        for amount in (None, -1, False, 0.0, "0", "unknown"):
            row, docs = case("open")
            obj = docs[row["costs_ref"]]
            obj["items"]["setup"]["amount"] = amount
            replace(row, docs, "costs_ref", obj)
            self.assertRaises(ValueError, validate, row, docs)

    def test_no_untraceable_zero(self):
        row, docs = case("open")
        obj = docs[row["costs_ref"]]
        obj["items"]["entry_fee"]["source"] = ""
        replace(row, docs, "costs_ref", obj)
        self.assertRaises(ValueError, validate, row, docs)

    def test_no_refund_credit_field(self):
        row, docs = case("open")
        obj = docs[row["costs_ref"]]
        obj["items"]["refundable_setup"]["credited"] = True
        replace(row, docs, "costs_ref", obj)
        self.assertRaises(ValueError, validate, row, docs)

    def test_modified_receipt(self):
        row, docs = case()
        docs[row["costs_ref"]]["items"]["setup"]["amount"] = 45
        self.assertRaises(ValueError, validate, row, docs)

    def test_different_record(self):
        row, docs = case()
        for key in ("rule", "id", "signal_ref", "entry_ref", "exit_ref", "after", "after_entry"):
            self.assertRaises(ValueError, validate, dict(row, **{key: digest("different")}), docs)

    def test_wrong_cost_role(self):
        row, docs = case("open")
        obj = docs[row["costs_ref"]]
        replace(row, docs, "costs_ref", dict(obj, role="evidence"))
        self.assertRaises(ValueError, validate, row, docs)

    def test_review_requires_separate_role_link_and_confirmation(self):
        for change in (dict(role="costs"), dict(confirmed=1), dict(confirmed=False),
                       dict(record=digest("other")), dict(costs_ref=digest("other"))):
            row, docs = case()
            obj = docs[row["review_ref"]]
            replace(row, docs, "review_ref", dict(obj, **change))
            self.assertRaises(ValueError, validate, row, docs)


if __name__ == "__main__":
    unittest.main()
