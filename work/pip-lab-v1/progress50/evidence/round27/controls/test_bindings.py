"""Invented single-lot examples. Run with Python 3.12 -B -I -S."""
import sys
import unittest
from copy import deepcopy
from pathlib import Path

here = Path(__file__).absolute().parent
sys.path[:0] = [str(here), str(here.parent), str(here.parents[1] / "round25")]
try:
    from bindings import validate
    from common import digest
    from fixtures27 import example
finally:
    del sys.path[:3]


def refund(row, n=2, source=None, **overrides):
    event = dict(id=f"return-{n}", sequence=n, at=row["exit"], amount=30000,
                 rule=row["rule"], trade_id=row["id"])
    event.update(overrides)
    source = digest(["refund", n]) if source is None else source
    review = digest({"sale": row["review_ref"], "source": source, "event": event})
    return dict(event, source_ref=source, review_ref=review)


class Bindings(unittest.TestCase):
    def setUp(self):
        self.case = example(deposit=60000, credits=[])["case"]
        self.row = self.case["rows"][0]
        self.a, self.b = refund(self.row), refund(self.row, 3)

    def reject(self, *events):
        with self.assertRaises(ValueError):
            validate(self.case, list(events))

    def test_no_refund(self):
        self.assertIsNone(validate(self.case, []))

    def test_split_same_second_without_mutation(self):
        refunds = [self.a, self.b]
        before = deepcopy((self.case, refunds))
        self.assertIsNone(validate(self.case, refunds))
        self.assertEqual(before, (self.case, refunds))

    def test_missing_sale(self):
        self.case = example(status="open")["case"]
        self.assertIsNone(validate(self.case, []))
        self.reject(refund(self.case["rows"][0]))

    def test_separate_credits_on_two_dates(self):
        packet = example(credits=[("2026-01-03T00:00:00Z", 1),
                                  ("2026-02-01T00:00:00Z", 99999)])
        self.assertIsNone(validate(packet["case"], packet["refunds"]))

    def test_earlier_tests_excluded(self):
        run = dict(rule=self.case["rule"], rows=self.case["rows"])
        self.case["history"] = [dict(run, digest=digest(run))]
        self.reject(self.a)

    def test_second_lot_excluded(self):
        self.case["rows"].append(dict(self.row, id="other"))
        self.reject(self.a)

    def test_reused_id(self):
        self.reject(refund(self.row, id=self.row["id"]))
        self.reject(self.a, refund(self.row, 3, id=self.a["id"]))

    def test_reused_source(self):
        self.reject(self.a, refund(self.row, 3, source=self.a["source_ref"]))

    def test_reused_review(self):
        self.reject(self.a, dict(self.b, review_ref=self.a["review_ref"]))

    def test_reused_across_roles(self):
        self.reject(self.a, refund(self.row, 3, source=self.a["review_ref"]))
        self.reject(dict(self.a, review_ref=self.a["source_ref"]))

    def test_all_prior_record_roles(self):
        for key in ("signal_ref", "entry_ref", "exit_ref", "costs_ref", "review_ref"):
            with self.subTest(key=key):
                self.reject(refund(self.row, source=self.row[key]))

    def test_existing_deposit_evidence(self):
        items = self.case["receipts"][self.row["costs_ref"]]["items"]
        self.reject(refund(self.row, source=items["refundable_setup"]["source"]))

    def test_wrong_lot_even_with_matching_review(self):
        self.reject(refund(self.row, trade_id="wrong"))

    def test_changed_rule(self):
        self.reject(refund(self.row, rule=digest("replacement")))
        self.case["rule"]["size"] = "changed"
        self.reject(self.a)

    def test_review_for_different_sale(self):
        self.reject(refund(dict(self.row, review_ref=digest("elsewhere"))))

    def test_review_binds_all_event_fields(self):
        for key, value in dict(id="renamed", sequence=8, at="2026-01-02T01:00:03Z",
                               amount=1, source_ref=digest("new")).items():
            with self.subTest(key=key):
                self.reject(dict(self.a, **{key: value}))

    def test_invalid_source_even_with_review(self):
        for ref in ("", "F"*64, "x"*64, ["bad"]):
            with self.subTest(ref=ref):
                self.reject(refund(self.row, source=ref))

    def test_malformed_identity(self):
        self.reject(dict(self.a, extra=1))
        self.reject({k: v for k, v in self.a.items() if k != "id"})
        self.reject(refund(self.row, id="   "))
        self.reject(refund(self.row, id=[]))
        self.reject(None)


if __name__ == "__main__":
    unittest.main()
