"""Run from round25 with Python 3.12 -B -m unittest calculator.test_chronology."""
from copy import deepcopy
from unittest import TestCase, main

from common import example_row, example_rule
from calculator.chronology import validate


AS_OF = "2026-01-03T00:00:00Z"


class ChronologyTests(TestCase):
    def setUp(self):
        self.row = example_row()
        self.rule = example_rule()

    def accepted(self, *, rule=None, as_of=AS_OF, **updates):
        row = dict(self.row, **updates)
        terms = rule if rule is not None else self.rule
        saved = deepcopy((row, terms))
        self.assertIsNone(validate(row, terms, as_of))
        self.assertEqual((row, terms), saved)

    def rejected(self, *, rule=None, as_of=AS_OF, **updates):
        row = dict(self.row, **updates)
        terms = rule if rule is not None else self.rule
        saved = deepcopy((row, terms))
        with self.assertRaises(ValueError):
            validate(row, terms, as_of)
        self.assertEqual((row, terms), saved)

    def test_closed_inclusive_start_and_as_of(self):
        self.accepted(as_of=self.row["exit"])
        self.accepted(stop_at=self.row["exit"])
        self.accepted(stop_at=self.row["entry"], exit=self.row["entry"], as_of=self.row["entry"])

    def test_missed_requires_absent_actions(self):
        missed = dict(status="missed", entry=None, exit=None, stop_at=None)
        self.accepted(**missed, as_of=self.row["signal"])
        for field in ("entry", "exit", "stop_at"):
            with self.subTest(field=field):
                self.rejected(**(missed | {field: self.row["entry"]}))
        self.rejected(**missed, signal=None)
        self.rejected(**missed, as_of="2025-12-31T23:59:59Z")

    def test_open_may_be_overdue_or_awaiting_stop_evidence(self):
        self.accepted(status="open", exit=None, as_of=self.row["entry"])
        self.accepted(status="open", exit=None)
        self.accepted(status="open", exit=None, stop_at=self.row["exit"])
        self.accepted(status="open", exit=None, stop_at=self.row["entry"], as_of=self.row["entry"])
        self.rejected(status="open")
        self.rejected(status="open", entry=None, exit=None)
        self.rejected(status="open", exit=None, stop_at="2026-01-01T01:00:01Z", as_of=self.row["entry"])
        self.rejected(status="open", exit=None, stop_at="2026-01-02T01:00:01Z")

    def test_frozen_start_and_signal_bounds(self):
        self.rejected(rule=dict(self.rule, frozen=self.rule["start"]))
        self.rejected(rule=dict(self.rule, frozen="2026-01-01T00:00:01Z"))
        self.rejected(signal="2025-12-31T23:59:59Z")
        self.rejected(signal=self.row["entry"])
        self.rejected(signal="2026-01-01T01:00:01Z")
        self.accepted(signal="2026-01-01T00:59:59Z")
        self.rejected(status="open", exit=None, as_of="2026-01-01T00:59:59Z")

    def test_exact_sale_no_grace(self):
        self.rejected(exit="2026-01-02T00:59:59Z")
        self.rejected(exit="2026-01-02T01:00:01Z")
        self.rejected(as_of="2026-01-02T00:59:59Z")
        self.rejected(entry=None)
        self.rejected(exit=None)

    def test_stop_preempts_scheduled_sale(self):
        stop = "2026-01-01T02:00:00Z"
        self.accepted(stop_at=stop, exit=stop, as_of=stop)
        self.rejected(stop_at=stop)
        self.rejected(stop_at=stop, exit="2026-01-01T01:59:59Z")
        self.rejected(stop_at=stop, exit="2026-01-01T02:00:01Z")
        self.rejected(stop_at=stop, exit=stop, as_of="2026-01-01T01:59:59Z")
        self.rejected(stop_at="2026-01-01T00:59:59Z", exit="2026-01-01T00:59:59Z")
        self.rejected(stop_at="2026-01-02T01:00:01Z", exit="2026-01-02T01:00:01Z")

    def test_hold_seconds_and_leap_day(self):
        one = dict(self.rule, hold_seconds=1)
        self.accepted(rule=one, entry="2028-02-28T23:59:59Z", exit="2028-02-29T00:00:00Z",
                      as_of="2028-02-29T00:00:00Z")
        self.rejected(rule=one)
        for value in (False, True, 86400.0, "86400", 0, -1, None, 10**30):
            with self.subTest(value=value):
                self.rejected(rule=dict(self.rule, hold_seconds=value))

    def test_utc_seconds_are_canonical_and_real(self):
        for value in ("2026-01-01T00:00Z", "2026-01-01 00:00:00Z", "2026-01-01T00:00:00+00:00",
                      "2026-01-01T00:00:00.000Z", "2026-01-01T00:00:00Z\n", "2026-01-01T00:00:00z",
                      "2026-01-01T00:00:00", "2026-01-01T00:00:60Z", "2026-02-29T00:00:00Z",
                      "2026-01-01T24:00:00Z", "", 0, False, []):
            with self.subTest(value=value):
                self.rejected(signal=value)
        for field in ("signal", "entry", "exit", "stop_at", "as_of"):
            with self.subTest(field=field):
                self.rejected(**{field: ""})
        for field in ("frozen", "start"):
            with self.subTest(field=field):
                self.rejected(rule=self.rule | {field: ""})

    def test_missing_keys_and_unknown_status(self):
        for field in ("status", "signal", "entry", "exit", "stop_at"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate({k: v for k, v in self.row.items() if k != field}, self.rule, AS_OF)
        for field in ("frozen", "start", "hold_seconds"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate(self.row, {k: v for k, v in self.rule.items() if k != field}, AS_OF)
        for status in (None, "late", "Closed", [], 0):
            with self.subTest(status=status):
                self.rejected(status=status)
        with self.assertRaises(ValueError):
            validate(None, self.rule, AS_OF)
        with self.assertRaises(ValueError):
            validate(self.row, [], AS_OF)


if __name__ == "__main__":
    main()
