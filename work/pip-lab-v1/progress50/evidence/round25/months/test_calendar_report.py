"""Synthetic UTC examples. Run Python 3.12 -B test_calendar_report.py."""
import unittest
from copy import deepcopy

from calendar_report import report


class CalendarTest(unittest.TestCase):
    def setUp(self):
        self.rule = {"start": "2026-11-01T00:00:00Z"}
        self.end = "2026-11-30T23:59:59Z"
        self.closed = dict(status="closed", signal="2026-11-30T22:00:00Z",
                           entry="2026-11-30T23:00:00Z", exit="2026-12-01T23:00:00Z")

    def test_empty_full_month(self):
        r = report([], self.rule, self.end)
        self.assertEqual(r, dict(elapsed_seconds=30 * 86400 - 1, full_months=1, partial_months=0,
                                closed=0, missed=0, open=0, months=[
                                    dict(month="2026-11", full=True, closed=0, missed=0,
                                         open=0, open_at_end=0)]))

    def test_midnight_includes_partial_month(self):
        r = report([], self.rule, "2026-12-01T00:00:00Z")
        self.assertEqual(r["elapsed_seconds"], 30 * 86400)
        self.assertEqual([m["full"] for m in r["months"]], [True, False])

    def test_zero_elapsed(self):
        r = report([dict(status="missed", signal=self.rule["start"])], self.rule, self.rule["start"])
        self.assertEqual((r["elapsed_seconds"], r["partial_months"], r["missed"]), (0, 1, 1))

    def test_leap_and_empty_months(self):
        r = report([], {"start": "2023-12-31T23:59:59Z"}, "2024-03-01T00:00:00Z")
        self.assertEqual(r["elapsed_seconds"], 60 * 86400 + 1)
        self.assertEqual([(m["month"], m["full"]) for m in r["months"]],
                         [("2023-12", False), ("2024-01", True), ("2024-02", True), ("2024-03", False)])

    def test_one_second_missing(self):
        for start, end in (("2026-11-01T00:00:01Z", self.end),
                           (self.rule["start"], "2026-11-30T23:59:58Z")):
            self.assertEqual(report([], {"start": start}, end)["full_months"], 0)

    def test_sale_at_cutoff_belongs_to_exit_month(self):
        r = report([self.closed], self.rule, self.closed["exit"])
        self.assertEqual((r["closed"], r["open"]), (1, 0))
        self.assertEqual([(m["closed"], m["open_at_end"]) for m in r["months"]], [(0, 1), (1, 0)])

    def test_missed_open_and_carryover(self):
        rows = [dict(status="missed", signal=self.rule["start"], entry=None, exit=None),
                dict(status="open", signal=self.end, entry="2026-12-01T00:00:00Z", exit=None)]
        before = deepcopy(rows)
        r = report(rows, self.rule, "2027-01-01T00:00:00Z")
        self.assertEqual((r["missed"], r["open"], r["closed"]), (1, 1, 0))
        self.assertEqual([(m["missed"], m["open"], m["open_at_end"]) for m in r["months"]],
                         [(1, 0, 0), (0, 1, 1), (0, 0, 1)])
        self.assertEqual(rows, before)
        self.assertEqual(r, report(iter(rows), self.rule, "2027-01-01T00:00:00Z"))

    def test_same_month_sale(self):
        r = report([dict(self.closed, exit=self.end)], self.rule, self.end)
        self.assertEqual((r["months"][0]["closed"], r["months"][0]["open_at_end"]), (1, 0))

    def test_reject_hidden_future_and_invalid_cases(self):
        for change in ({}, {"exit": None}, {"exit": self.closed["signal"]}, {"status": "open"},
                       {"status": "missed"}, {"status": "unknown"}, {"entry": self.closed["exit"]},
                       {"signal": "2026-10-31T23:59:59Z"}, {"signal": self.closed["exit"]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                report([dict(self.closed, **change)], self.rule, self.end)

    def test_reject_wrong_clock(self):
        for end in ("2026-10-31T23:59:59Z", "2026-11-30T23:59:59", "2026-11-30 23:59:59Z",
                    "2026-11-31T00:00:00Z", "2026-11-30T23:59:59.1Z", None):
            with self.subTest(end=end), self.assertRaises(ValueError):
                report([], self.rule, end)


if __name__ == "__main__":
    unittest.main()
