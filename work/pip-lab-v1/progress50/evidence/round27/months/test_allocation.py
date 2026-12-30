"""Invented cash flows and calendar boundaries. Run with Python 3.12 -B -I -S."""
import unittest
from copy import deepcopy
from itertools import combinations_with_replacement
from pathlib import Path
from runpy import run_path

report = run_path(str(Path(__file__).with_name("allocation.py")))["report"]


class AllocationTest(unittest.TestCase):
    start = "2026-01-01T00:00:00Z"
    end = "2026-03-31T23:59:59Z"

    def setUp(self):
        self.buy = dict(at="2026-01-31T22:00:00Z", sequence=0, kind="buy",
                        amount=620000, cash=7380000, reserved=117999)
        self.sale = dict(at="2026-01-31T23:59:59Z", sequence=1, kind="sell",
                         amount=494499, cash=7874499, reserved=117999)
        self.refund = dict(at="2026-03-01T00:00:00Z", sequence=2, kind="refund",
                           amount=117999, cash=7992498, reserved=0)
        self.events = [self.buy, self.sale, self.refund]

    def test_refund_date_and_zero_month(self):
        prior = deepcopy(self.events)
        jan, feb, mar = report(self.events, self.start, self.end)
        self.assertEqual(jan, dict(month="2026-01", full=True, opening_cash=8000000, purchases=620000,
                                   sale_proceeds=494499, refunds=0, closing_cash=7874499, closing_refundable=117999))
        self.assertEqual(feb, dict(month="2026-02", full=True, opening_cash=7874499, purchases=0,
                                   sale_proceeds=0, refunds=0, closing_cash=7874499, closing_refundable=117999))
        self.assertEqual(mar, dict(month="2026-03", full=True, opening_cash=7874499, purchases=0,
                                   sale_proceeds=0, refunds=117999, closing_cash=7992498, closing_refundable=0))
        self.assertEqual(self.events, prior)
        self.assertEqual(report(iter(self.events), self.start, self.end), [jan, feb, mar])

    def test_open_lot_and_no_early_cash(self):
        for events, cash in (([self.buy], 7380000), ([self.buy, self.sale], 7874499)):
            rows = report(events, self.start, self.end)
            self.assertTrue(all((r["closing_cash"], r["closing_refundable"], r["refunds"]) ==
                                (cash, 117999, 0) for r in rows))

    def test_same_second_return_is_separate_receipt(self):
        self.refund["at"] = self.sale["at"]
        row, = report(self.events, self.start, self.sale["at"])
        self.assertEqual((row["sale_proceeds"], row["refunds"], row["closing_cash"],
                          row["closing_refundable"]), (494499, 117999, 7992498, 0))

    def test_split_returns_across_months(self):
        self.sale["at"] = "2026-02-01T00:00:00Z"
        first = dict(self.refund, at=self.sale["at"], amount=50000, cash=7924499, reserved=67999)
        second = dict(self.refund, sequence=3, amount=67999)
        rows = report([self.buy, self.sale, first, second], self.start, second["at"])
        self.assertEqual([(r["sale_proceeds"], r["refunds"], r["closing_cash"], r["closing_refundable"])
                          for r in rows], [(0, 0, 7380000, 117999), (494499, 50000, 7924499, 67999),
                                           (0, 67999, 7992498, 0)])
        self.assertFalse(rows[2]["full"])

    def test_no_deposit_and_no_activity_before_purchase(self):
        self.buy.update(at="2026-03-01T00:00:00Z", reserved=0)
        self.sale.update(at=self.end, reserved=0)
        rows = report([self.buy, self.sale], self.start, self.end)
        self.assertEqual([r["closing_cash"] for r in rows], [8000000, 8000000, 7874499])
        self.assertTrue(all(r["closing_refundable"] == 0 for r in rows))

    def test_reject_repeated_future_or_unbalanced_return(self):
        rejected = [self.events + [self.refund], [self.buy, self.refund], [self.sale],
                    [self.buy, dict(self.sale, at=self.buy["at"])], [self.buy, self.buy]]
        for change in (dict(at="2026-04-01T00:00:00Z"), dict(at=self.buy["at"]), dict(amount=True),
                       dict(amount=117999.0), dict(amount=0), dict(sequence=7), dict(cash=7992497),
                       dict(amount=118000, cash=7992499), dict(reserved=1)):
            rejected.append([self.buy, self.sale, dict(self.refund, **change)])
        for events in rejected:
            with self.subTest(events=events), self.assertRaises(ValueError):
                report(events, self.start, self.end)

    def test_empty_months_across_year_and_leap_day(self):
        rows = report([], "2023-12-31T23:59:59Z", "2024-03-01T00:00:00Z")
        self.assertEqual([(r["month"], r["full"]) for r in rows],
                         [("2023-12", False), ("2024-01", True),
                          ("2024-02", True), ("2024-03", False)])

    def test_every_distribution_of_four_events_across_five_months(self):
        months = ["2023-12", "2024-01", "2024-02", "2024-03", "2024-04"]
        events = [self.buy, self.sale, dict(self.refund, amount=40000, cash=7914499, reserved=77999),
                  dict(self.refund, sequence=3, amount=77999)]
        checks = 0
        for dates in combinations_with_replacement(months, 4):
            for i, event in enumerate(events):
                event["at"] = dates[i] + f"-01T00:00:0{i}Z"
            for length in range(5):
                sample = events[:length]
                rows = report(sample, "2023-12-01T00:00:00Z", "2024-04-30T23:59:59Z")
                for m, row in zip(months, rows, strict=True):
                    before = [e for e in sample if e["at"][:7] < m]
                    through = [e for e in sample if e["at"][:7] <= m]
                    self.assertEqual(row["opening_cash"], before[-1]["cash"] if before else 8000000)
                    self.assertEqual(row["closing_cash"], through[-1]["cash"] if through else 8000000)
                    self.assertEqual(row["closing_refundable"], through[-1]["reserved"] if through else 0)
                    checks += 1
        self.assertEqual(checks, 1750)

    def test_partial_even_if_one_second_short(self):
        for start, end in (("2026-03-01T00:00:01Z", self.end),
                           ("2026-03-01T00:00:00Z", "2026-03-31T23:59:58Z"),
                           (self.end, self.end)):
            with self.subTest(start=start, end=end):
                self.assertFalse(report([], start, end)[0]["full"])

    def test_invalid_calendar(self):
        for end in ("2025-12-31T23:59:59Z", "2026-02-29T00:00:00Z", "2026-02-01 00:00:00Z",
                    "2026-03-01T00:00:00.5Z", "2026-02-01T00:00:00", None):
            with self.subTest(end=end), self.assertRaises(ValueError):
                report([], self.start, end)


if __name__ == "__main__":
    unittest.main()
