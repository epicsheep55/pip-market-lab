"""Synthetic deposit states. Python 3.12 -B -I -S test_holds.py."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest

explain = run_path(str(Path(__file__).with_name("holds.py")))["explain"]
SALE = "2026-01-31T23:59:59Z"
DUE = "2026-02-01T00:00:00Z"
AFTER = "2026-02-01T00:00:01Z"


def case(deposit=10, due=DUE, payments=(), as_of=AFTER, status="closed"):
    """Only fields consumed by the explanation after upstream receipt checks."""
    row = dict(id="synthetic", status=status, exit=SALE if status == "closed" else None)
    claims = [dict(trade_id="synthetic", refundable_setup=deposit, due_at=due)] if deposit else []
    refunds = [dict(trade_id="synthetic", at=t, amount=a) for t, a in payments]
    return dict(row=row, claims=claims, refunds=refunds, as_of=as_of,
                reserved=deposit - sum(a for t, a in payments))


class HoldTests(unittest.TestCase):
    def check(self, expected, held, late=False, **kw):
        data = case(**kw)
        original = deepcopy(data)
        result = explain(**data)
        self.assertEqual(data, original)
        self.assertEqual(set(result), {"held", "refund_state", "reason", "late"})
        self.assertEqual(result["refund_state"], expected)
        self.assertIs(result["held"], held)
        self.assertIs(result["late"], late)
        self.assertIs(type(result["reason"]), str)
        self.assertTrue(result["reason"].strip())

    def test_open_sale_with_or_without_a_deposit(self):
        for deposit in (0, 10):
            self.check("open_sale", True, status="open", deposit=deposit, due=None)

    def test_no_deposit(self):
        self.check("not_required", False, deposit=0)

    def test_no_known_due_time(self):
        self.check("undated", True, due=None)
        self.check("partial", True, due=None, payments=[(SALE, 1)])
        self.check("complete", False, due=None, payments=[(AFTER, 10)])

    def test_no_refund_around_the_deadline(self):
        self.check("pending", True, as_of=SALE)
        self.check("pending", True, as_of=DUE)
        self.check("overdue", True, True, as_of=AFTER)

    def test_unpaid_balance_after_partial_refund(self):
        for at in (SALE, DUE, AFTER):
            self.check("partial", True, at > DUE, payments=[(SALE, 9)], as_of=at)
        self.check("partial", True, True, payments=[(AFTER, 2)])

    def test_repaid_exactly_on_time_is_complete_even_if_checked_later(self):
        self.check("complete", False, payments=[(DUE, 10)], as_of=AFTER)
        self.check("complete", False, due=SALE, payments=[(SALE, 10)], as_of=SALE)
        self.check("complete", False, payments=[(SALE, 5), (DUE, 2), (DUE, 3)])

    def test_late_final_payment_clears_hold(self):
        self.check("paid_late", False, True, payments=[(AFTER, 10)])
        self.check("paid_late", False, True, payments=[(SALE, 5), (DUE, 4), (AFTER, 1)])

    def test_reject_open_refunds_and_open_due_dates(self):
        for data in (case(status="open"), case(status="open", due=None, payments=[(SALE, 10)])):
            with self.assertRaises(ValueError):
                explain(**data)

    def test_reject_inconsistent_reserve_and_claims(self):
        for changes in (dict(reserved=0), dict(reserved=True), dict(reserved=10.0),
                        dict(claims=[]), dict(claims=case()["claims"]*2),
                        dict(claims=[dict(trade_id="other", refundable_setup=10, due_at=None)]),
                        dict(claims=[dict(trade_id="synthetic", refundable_setup=True, due_at=None)]),
                        dict(claims=[dict(trade_id="synthetic", refundable_setup=10)])):
            with self.assertRaises(ValueError):
                explain(**(case() | changes))

    def test_reject_invalid_times(self):
        before = "2026-01-31T23:59:58Z"
        for data in (case(due=before), case(as_of=before), case(due="2026-02-29T00:00:00Z"),
                     case(as_of=AFTER[:-1]), case(payments=[(before, 10)]),
                     case(payments=[(AFTER, 10)], as_of=DUE),
                     case(payments=[(DUE, 5), (SALE, 5)])):
            with self.assertRaises(ValueError):
                explain(**data)

    def test_reject_invalid_payments(self):
        for amount in (True, 0, -1, 0.5, 11):
            with self.assertRaises(ValueError):
                explain(**case(payments=[(SALE, amount)]))
        wrong = case(payments=[(SALE, 10)])
        wrong["refunds"][0]["trade_id"] = "another"
        with self.assertRaises(ValueError):
            explain(**wrong)


if __name__ == "__main__":
    unittest.main()
