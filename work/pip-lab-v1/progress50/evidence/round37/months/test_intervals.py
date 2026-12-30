"""Synthetic dates only. Run under Python 3.12 -B -I -S."""
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from itertools import combinations
from pathlib import Path
from runpy import run_path
import unittest

module = run_path(str(Path(__file__).with_name("intervals.py")))
coalesce = module["coalesce"]
conflicts = module["conflicts"]


class IntervalsTest(unittest.TestCase):
    def setUp(self):
        self.windows = [
            dict(start="2024-03-02", end="2024-03-04", role="protected", venue="b"),
            dict(start="2024-02-29", end="2024-03-01", role="context", venue="a"),
        ]

    def test_empty(self):
        self.assertEqual(coalesce([]), [])
        self.assertIs(conflicts([], "2024-02-29T00:00:00Z", "2024-02-29T00:00:01Z"), False)

    def test_union_across_venues_and_roles_preserves_original(self):
        rows = self.windows + [
            dict(start="2024-03-01", end="2024-03-02", role="reserved", venue="other"),
            dict(start="2024-02-28", end="2024-03-01", extra=True),
            dict(start="2024-02-29", end="2024-03-01"),
            dict(start="2024-03-03", end="2024-03-07"),
            dict(start="2024-03-08", end="2024-03-09"),
        ]
        before = deepcopy(rows)
        result = coalesce(rows)
        self.assertEqual(result, [["2024-02-28", "2024-03-07"], ["2024-03-08", "2024-03-09"]])
        result[0][0] = "changed"
        self.assertEqual(rows, before)

    def test_nested_window_does_not_shorten_union(self):
        self.assertEqual(coalesce(self.windows + [dict(start="2023-12-31", end="2025-01-01")]),
                         [["2023-12-31", "2025-01-01"]])

    def test_no_conflict_touching_either_side_or_exact_gap(self):
        for start, end in (("2024-02-28T23:59:59Z", "2024-02-29T00:00:00Z"),
                           ("2024-03-01T00:00:00Z", "2024-03-02T00:00:00Z"),
                           ("2024-03-04T00:00:00Z", "2024-03-04T00:00:01Z")):
            with self.subTest(start=start):
                self.assertIs(conflicts(self.windows, start, end), False)

    def test_one_second_intersections_and_containment(self):
        for start, end in (("2024-02-28T23:59:59Z", "2024-02-29T00:00:01Z"),
                           ("2024-02-29T23:59:59Z", "2024-03-02T00:00:00Z"),
                           ("2024-03-01T00:00:00Z", "2024-03-02T00:00:01Z"),
                           ("2024-03-03T23:59:59Z", "2024-03-04T00:00:00Z"),
                           ("2024-03-03T12:00:00Z", "2024-03-03T12:00:01Z"),
                           ("2024-01-01T00:00:00Z", "2024-05-01T00:00:00Z")):
            with self.subTest(start=start):
                self.assertIs(conflicts(self.windows, start, end), True)

    def test_reserved_across_new_year(self):
        reserved = [dict(start="2025-12-31", end="2026-01-02", role="reserved")]
        self.assertTrue(conflicts(reserved, "2025-12-31T23:59:59Z", "2026-01-01T00:00:00Z"))
        self.assertFalse(conflicts(reserved, "2026-01-02T00:00:00Z", "2026-01-02T00:00:01Z"))

    def test_bad_container_or_window_including_after_early_match(self):
        for windows in (None, {}, (), "window", [None], [[]], [{}], [dict(start="2024-01-01")],
                        self.windows + [dict(start="2024-01-02", end="2024-01-01")],
                        [dict(start="2024-01-01", end="2024-01-01")]):
            with self.subTest(windows=windows):
                with self.assertRaises(ValueError):
                    coalesce(windows)
                with self.assertRaises(ValueError):
                    conflicts(windows, "2024-02-29T00:00:00Z", "2024-02-29T00:00:01Z")

    def test_dates_have_exact_format(self):
        for bad in ("2024-2-29", "20240229", "2023-02-29", "2024-02-29T00:00:00Z",
                    "2024-W09-4", "2024-04-31", "", 20240229, None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                coalesce([dict(start=bad, end="2024-04-01")])

    def test_reverse_or_empty_proposal_even_without_windows(self):
        for end in ("2024-03-01T00:00:00Z", "2024-02-29T23:59:59Z"):
            with self.subTest(end=end), self.assertRaises(ValueError):
                conflicts([], "2024-03-01T00:00:00Z", end)

    def test_proposals_require_exact_utc_seconds(self):
        for bad in ("2024-03-01", "2024-03-01T00:00:00", "2024-03-01T00:00:00+00:00",
                    "2024-03-01T00:00:00.000Z", "2024-03-01 00:00:00Z", "2024-03-01T00:00:00z",
                    "2024-03-01T24:00:00Z", "2024-03-01T00:00:60Z", "2023-02-29T00:00:00Z",
                    "2024-W09-4T00:00:00Z", "", None, 1):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    conflicts([], bad, "2024-05-01T00:00:00Z")
                with self.assertRaises(ValueError):
                    conflicts([], "2023-01-01T00:00:00Z", bad)

    def test_every_pair_of_times_near_four_edges(self):
        edges = [datetime(2024, 2, 29, tzinfo=UTC) + timedelta(days=n) for n in (0, 1, 2, 4)]
        instants = [t + timedelta(seconds=offset) for t in edges for offset in (-1, 0, 1)]
        for a, b in combinations(instants, 2):
            expected = any(min(b, hi) - max(a, lo) >= timedelta(seconds=1)
                           for lo, hi in zip(edges[::2], edges[1::2], strict=True))
            start, end = (d.isoformat().replace("+00:00", "Z") for d in (a, b))
            self.assertIs(conflicts(self.windows, start, end), expected, (start, end))


if __name__ == "__main__":
    unittest.main()
