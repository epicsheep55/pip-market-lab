"""Synthetic-only supplement invalidation tests. Run with Python 3.12 -I -S -B."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

if __name__ == "__main__":
    here = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(here), str(here.parent / "round25")]

from common import digest
from fixtures27 import example
from regimes.revocation import compare, snapshot


FIRST = "2026-01-02T01:00:00Z"
SECOND = "2026-01-25T02:00:00Z"
REPORT = "2026-02-28T23:59:59Z"
LATER = "2026-03-01T00:00:00Z"
END = "2026-03-02T00:00:00Z"
PAID = [(FIRST, 10000), (SECOND, 20000)]


class Revocation(unittest.TestCase):
    def setUp(self):
        self.envelope = example(credits=PAID, as_of=REPORT)
        self.receipt = snapshot(self.envelope)

    def check(self, status, first, envelope=None, receipt=None):
        data = self.envelope if envelope is None else envelope
        previous = self.receipt if receipt is None else receipt
        saved = deepcopy((previous, data))
        result = compare(previous, data)
        self.assertEqual((previous, data), saved)
        self.assertEqual(set(result), {"status", "first_changed", "reason"})
        self.assertEqual((result["status"], result["first_changed"]), (status, first))
        self.assertTrue(result["reason"])

    def test_content_round_trip(self):
        before = deepcopy(self.envelope)
        raw = json.dumps(snapshot(self.envelope), sort_keys=True)
        self.assertEqual(before, self.envelope)
        self.assertNotIn("trial-1", raw)
        self.assertEqual(self.receipt["refunds"], [digest(r) for r in before["refunds"]])
        self.check("same", None, json.loads(json.dumps(before, sort_keys=True)), json.loads(raw))

    def test_unchanged_empty_and_open_cases(self):
        for item in (example(deposit=0), example(status="open"), example(credits=[])):
            self.check("same", None, item, snapshot(item))

    def test_report_alone_advances(self):
        self.envelope["case"]["as_of"] = LATER
        self.assertNotEqual(snapshot(self.envelope)["digest"], self.receipt["digest"])
        self.check("advanced", None)

    def test_report_cannot_move_backward(self):
        self.envelope["case"]["as_of"] = SECOND
        self.check("review_required", 0)

    def test_append_first_refund(self):
        item = example(credits=[(LATER, 10000)], as_of=LATER)
        self.check("advanced", 2, item, snapshot(example(credits=[])))

    def test_multiple_later_and_simultaneous_refunds(self):
        later = PAID + [(LATER, 1), (LATER, 200), (END, 500)]
        item = example(credits=later, as_of=END)
        self.check("advanced", 4, item)
        self.check("same", None, item, snapshot(item))

    def test_report_is_inclusive(self):
        for time in (SECOND, REPORT):
            with self.subTest(time=time):
                self.check("review_required", 4, example(credits=PAID + [(time, 1)], as_of=END))

    def test_unobserved_refund(self):
        item = example(credits=PAID + [(END, 1)], as_of=LATER)
        self.check("review_required", 4, item)
        with self.assertRaises(ValueError):
            snapshot(item)

    def test_past_or_future_due_date_change(self):
        for due in (FIRST, END):
            item = example(credits=PAID, due_at=due)
            self.assertNotEqual(snapshot(item)["digest"], self.receipt["digest"])
            self.check("review_required", 0, item)

    def test_removed_claim(self):
        self.envelope["claims"].clear()
        self.check("review_required", 0)

    def test_frozen_rule_edit_with_same_supplied_hash(self):
        self.envelope["case"]["rule"]["costs"] += " revised"
        self.check("review_required", 0)

    def test_sale_row_edit_with_unchanged_references(self):
        self.envelope["case"]["rows"][0]["after"] += 1
        self.check("review_required", 0)

    def test_underlying_proof_changes_without_reference_change(self):
        case = self.envelope["case"]
        ref = case["rows"][0]["costs_ref"]
        case["receipts"][ref]["items"]["entry_fee"]["source"] = digest("changed")
        self.check("review_required", 0)

    def test_earliest_changed_refund_precedes_later_append(self):
        item = example(credits=[(FIRST, 9), (SECOND, 7), (END, 1)], as_of=END)
        self.check("review_required", 2, item)

    def test_changed_refund_reference(self):
        for field in ("source_ref", "review_ref"):
            item = deepcopy(self.envelope)
            item["refunds"][1][field] = digest("changed")
            self.check("review_required", 3, item)

    def test_deleted_or_reordered_refund(self):
        for index in (0, 1):
            item = deepcopy(self.envelope)
            del item["refunds"][index]
            self.check("review_required", 2 + index, item)
        self.envelope["refunds"].reverse()
        self.check("review_required", 2)

    def test_backdated_inside_new_batch(self):
        item = example(credits=PAID + [(END, 2), (LATER, 3)], as_of=END)
        self.check("review_required", 5, item)

    def test_invalid_prior_receipt(self):
        for bad in ({}, dict(self.receipt, refunds=[]), dict(self.receipt, as_of=FIRST),
                    dict(self.receipt, digest="0" * 64)):
            self.check("review_required", 0, receipt=bad)

    def test_malformed_report_fails_closed(self):
        for time in (None, "2026-02-29T00:00:00Z", "2026-02-28T23:59:59.0Z"):
            self.envelope["case"]["as_of"] = time
            self.check("review_required", 0)
            with self.assertRaises(ValueError):
                snapshot(self.envelope)


if __name__ == "__main__":
    unittest.main()
