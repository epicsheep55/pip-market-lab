"""Synthetic examples. From round27 run python -B -m unittest calculator.test_timeline."""
from copy import deepcopy
from unittest import TestCase, main

from calculator.timeline import validate


SALE = "2028-02-29T23:59:59Z"
LATER = "2028-03-01T00:00:00Z"
CUTOFF = "2028-03-01T00:00:01Z"
TRADE = {"id": "mock-sale", "status": "closed", "entry": "2028-02-28T23:59:59Z", "exit": SALE}


def release(index=2, at=SALE):
    return {"trade_id": "mock-sale", "sequence": index, "at": at}


class RefundTimelineTests(TestCase):
    def check(self, events, *, rows=None, cutoff=CUTOFF, accept=False):
        args = ([TRADE] if rows is None else rows, events, cutoff)
        saved = deepcopy(args)
        if accept:
            self.assertIsNone(validate(*args))
        else:
            with self.assertRaises(ValueError):
                validate(*args)
        self.assertEqual(args, saved)

    def test_no_refund(self):
        self.check([], accept=True)
        self.check([], rows=[TRADE | {"status": "open", "exit": None}], accept=True)

    def test_same_second_sale_and_cutoff(self):
        self.check([release(), release(3), release(4)], cutoff=SALE, accept=True)
        self.check([release(at=CUTOFF)], accept=True)

    def test_order_across_midnight_and_ties(self):
        self.check([release(), release(3, LATER), release(4, LATER), release(5, CUTOFF)], accept=True)
        self.check([release(at=CUTOFF), release(3, LATER)])
        self.check([release(at=LATER), release(3, SALE)])

    def test_no_early_or_future_refunds(self):
        self.check([release(at="2028-02-29T23:59:58Z")])
        self.check([release(), release(3, "2028-03-01T00:00:02Z")])
        self.check([release()], cutoff="2028-02-29T23:59:58Z")
        self.check([], cutoff="2028-02-29T23:59:58Z")

    def test_indices_are_exact_integers_without_restart(self):
        for bad in (None, -1, 0, 1, 3, "2", 2.0, False, True):
            with self.subTest(index=bad):
                self.check([release(bad)])
        self.check([release(), release(2)])
        self.check([release(), release(4)])
        self.check([release(), release(2, LATER)])
        self.check([release(), release(3, LATER), release(3, CUTOFF)])

    def test_reference_must_be_a_single_closed_trade(self):
        for rows in ([], [TRADE, TRADE], [None], [TRADE | {"status": "open", "exit": None}],
                     [TRADE | {"status": "missed"}], [TRADE | {"id": None}], [TRADE | {"exit": None}]):
            with self.subTest(rows=rows):
                self.check([release()], rows=rows)
        self.check([release() | {"trade_id": "other"}])
        self.check([release(), release(3) | {"trade_id": "other"}])

    def test_canonical_utc_everywhere(self):
        for bad in (None, "", False, 0, "2028-02-29T23:59Z", "2028-02-29T23:59:59+00:00",
                    "2028-02-29T23:59:59.000Z", "2028-02-29T23:59:59z", "2028-02-29T23:59:59Z\n",
                    "2028-02-29 23:59:59Z", "2027-02-29T23:59:59Z", "2028-02-29T23:59:60Z"):
            with self.subTest(value=bad):
                self.check([release(at=bad)])
                self.check([release()], rows=[TRADE | {"exit": bad}])
                self.check([release()], cutoff=bad)

    def test_no_silent_defaults(self):
        for field in release():
            with self.subTest(field=field):
                self.check([{k: v for k, v in release().items() if k != field}])
        self.check(None)
        self.check([None])
        self.check({})


if __name__ == "__main__":
    main()
