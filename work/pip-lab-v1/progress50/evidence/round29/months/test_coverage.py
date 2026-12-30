"""Synthetic boundary checks. Run with Python 3.12 -B -I -S."""
import unittest
from copy import deepcopy
from pathlib import Path
from runpy import run_path

validate = run_path(str(Path(__file__).with_name("coverage.py")))["validate"]


def sample(*times, start=1, end=300001):
    return dict(start_ms=start, end_ms=end, captured_ms=end,
                rows=[dict(at_ms=t) for t in times])


class CoverageTest(unittest.TestCase):
    def test_boundaries_and_ties(self):
        snap = sample(90001, 90001, 210001, 210001)
        before = deepcopy(snap)
        self.assertIsNone(validate(snap))
        self.assertEqual(snap, before)

    def test_shortest_possible_sample(self):
        self.assertIsNone(validate(sample(1, end=2)))
        limit = 2**53 - 1
        self.assertIsNone(validate(sample(limit - 1, start=limit - 1, end=limit)))

    def test_single_row_touches_both_limits(self):
        self.assertIsNone(validate(sample(90001, end=180001)))
        for t in (90000, 90002):
            with self.subTest(t=t), self.assertRaises(ValueError):
                validate(sample(t, end=180001))

    def test_internal_gap_exceeded_by_one(self):
        with self.assertRaises(ValueError):
            validate(sample(90000, 210001))

    def test_decreasing_rows_are_never_sorted(self):
        snap = sample(90001, 90000, 150000, 210001)
        before = deepcopy(snap)
        with self.assertRaises(ValueError):
            validate(snap)
        self.assertEqual(snap, before)

    def test_half_open_membership(self):
        self.assertIsNone(validate(sample(10, 19, start=10, end=20)))
        for times in ((9, 10), (10, 20), (10, 21)):
            with self.subTest(times=times), self.assertRaises(ValueError):
                validate(sample(*times, start=10, end=20))

    def test_observation_and_capture_order(self):
        snap = sample(10, start=10, end=11)
        self.assertIsNone(validate(dict(snap, captured_ms=2**53-1)))
        for changes in ({"captured_ms": 10}, {"start_ms": 11}, {"start_ms": 12}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate(dict(snap, **changes))

    def test_clocks_require_exact_safe_positive_integers(self):
        for key in ("start_ms", "end_ms", "captured_ms", "at_ms"):
            for value in (0, -1, 2**53, 1.0, 2.0, "1", None, True, False):
                snap = sample(1, end=2)
                target = snap["rows"][0] if key == "at_ms" else snap
                target[key] = value
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    validate(snap)

    def test_missing_fields(self):
        for key in ("start_ms", "end_ms", "captured_ms", "rows"):
            snap = sample(1, end=2)
            del snap[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(snap)

    def test_incomplete_or_nonlist_rows(self):
        valid = {"at_ms": 1}
        for rows in ([], None, (valid,), iter([valid]), valid, [valid, {}], [valid, None], [valid, 1]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                validate(dict(sample(1, end=2), rows=rows))
        with self.assertRaises(ValueError):
            validate(None)

    def test_limits_independently_and_in_combination(self):
        for first in (89999, 90000, 90001):
            for gap in (119999, 120000, 120001):
                for last in (89999, 90000, 90001):
                    a = 1 + first
                    b = a + gap
                    snap = sample(a, b, end=b + last)
                    with self.subTest(first=first, gap=gap, last=last):
                        if first <= 90000 and gap <= 120000 and last <= 90000:
                            self.assertIsNone(validate(snap))
                        else:
                            with self.assertRaises(ValueError):
                                validate(snap)


if __name__ == "__main__":
    unittest.main()
