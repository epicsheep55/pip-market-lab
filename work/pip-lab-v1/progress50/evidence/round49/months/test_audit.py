"""Synthetic tests only. Run with Python 3.12 -B -I -S."""
import unittest
from copy import deepcopy
from decimal import Decimal, localcontext
from pathlib import Path
from runpy import run_path

module = run_path(str(Path(__file__).with_name("audit.py")))
validate, age, uninterrupted = (module[key] for key in ("validate", "age", "uninterrupted"))


def review(i=0, cycle=1, at=100, migration_at=10):
    return dict(i=i, cycle=cycle, at=at, migration_at=migration_at)


class TimelineTest(unittest.TestCase):
    def test_indexed_ties_and_gaps_preserved(self):
        rows = [review(), review(1, 1, 100, None), review(2, 3, 121.125)]
        before = deepcopy(rows)
        self.assertIsNone(validate(rows))
        self.assertEqual(rows, before)
        self.assertFalse(uninterrupted(rows[0], rows[1]))
        self.assertFalse(uninterrupted(rows[1], rows[2]))

    def test_missing_repeated_reordered_indices(self):
        for ordinals in ([1], [0, 0], [0, 2], [0, 2, 1], [False], [0, True], [0.0], [0, "1"]):
            with self.subTest(ordinals=ordinals), self.assertRaises(ValueError):
                validate([review(i) for i in ordinals])

    def test_requires_original_list_and_explicit_fields(self):
        for invalid in (None, [], (), (review(),), {}, [None], [review(), review()]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate(invalid)
        for key in review():
            row = review()
            del row[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate([row])

    def test_bad_cycles_and_reversal(self):
        for cycle in (0, -1, False, True, 1.0, "1", None):
            with self.subTest(cycle=cycle), self.assertRaises(ValueError):
                validate([review(cycle=cycle)])
        with self.assertRaises(ValueError):
            validate([review(cycle=2), review(i=1, cycle=1, at=101)])

    def test_time_reversal_even_with_new_cycle(self):
        for cycle in (1, 2):
            with self.subTest(cycle=cycle), self.assertRaises(ValueError):
                validate([review(), review(1, cycle, 99.999)])

    def test_invalid_timestamp_types_and_values(self):
        for name in ("at", "migration_at"):
            for bad in (False, True, 0, -1, -1.1, "10", Decimal("10"), [], float("nan"),
                        float("inf"), float("-inf")):
                row = review(**{name: bad})
                with self.subTest(name=name, bad=bad):
                    with self.assertRaises(ValueError):
                        validate([row])
                    with self.assertRaises(ValueError):
                        age(row)
        with self.assertRaises(ValueError):
            validate([review(at=None)])

    def test_missing_and_future_proof_unknown(self):
        for migration in (None, 100.000001):
            row = review(migration_at=migration)
            self.assertIsNone(validate([row]))
            self.assertEqual(age(row), "unknown")

    def test_age_boundaries(self):
        for migration, expected in ((100, "fresh"), (10, "fresh"), (10.000001, "fresh"),
                                    (9.999999, "stale"), (1, "stale")):
            with self.subTest(migration=migration):
                self.assertEqual(age(review(migration_at=migration)), expected)

    def test_adjacent_cycle_and_elapsed_boundaries(self):
        for at, expected in ((99, False), (100, False), (100.0001, True),
                             (219.999, True), (220, True), (220.0001, False)):
            with self.subTest(at=at):
                self.assertIs(uninterrupted(review(), review(9, 2, at)), expected)
        for cycle in (1, 2, 4):
            self.assertFalse(uninterrupted(review(cycle=2), review(1, cycle, 101)))

    def test_decimal_precision_at_both_cutoffs(self):
        with localcontext() as context:
            context.prec = 3
            self.assertEqual(age(review(at=90.01, migration_at=0.01)), "fresh")
            self.assertEqual(age(review(at=90.01000001, migration_at=0.01)), "stale")
            self.assertTrue(uninterrupted(review(at=0.01), review(1, 2, 120.01)))
            self.assertFalse(uninterrupted(review(at=0.01), review(1, 2, 120.01000001)))


if __name__ == "__main__":
    unittest.main()
