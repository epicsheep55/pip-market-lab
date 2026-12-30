"""Synthetic clock exercises. Python 3.12 -B -I -S test_audit.py."""
from copy import deepcopy
from decimal import Decimal, localcontext
from pathlib import Path
from runpy import run_path
import unittest

clocks = run_path(str(Path(__file__).with_name("audit.py")))["clocks"]


def visit(at, migration, cycle=1):
    return dict(at=at, migration_at=migration, cycle=cycle)


class ClockTests(unittest.TestCase):
    def test_first_visit(self):
        item = visit(150.0, 60)
        result = clocks(None, item)
        self.assertEqual(result, dict(at=150.0, migration_at=60, age="fresh", age_s="90",
                                     elapsed_s=None, cycle_gap=None, gap=False, advanced=False))
        self.assertIs(result["at"], item["at"])
        self.assertIs(result["migration_at"], item["migration_at"])

    def test_age_threshold_and_unknowns(self):
        for stamp, age, seconds in ((None, "unknown", None), (150.001, "unknown", "-0.001"),
                                    (150, "fresh", "0"), (60.001, "fresh", "89.999"),
                                    (60, "fresh", "90"), (59.999, "stale", "90.001")):
            with self.subTest(stamp=stamp):
                result = clocks(None, visit(150, stamp))
                self.assertEqual((result["age"], result["age_s"]), (age, seconds))

    def test_gap_and_missed_cycles(self):
        previous = visit(10, 8, 9)
        for cycle, at, missed, gap in ((10, 130, 0, False), (10, 130.000001, 0, True),
                                       (10, 11, 0, False), (9, 11, 0, True),
                                       (11, 12, 1, True), (19, 500, 9, True)):
            with self.subTest(cycle=cycle, at=at):
                result = clocks(previous, visit(at, None, cycle))
                self.assertEqual((result["cycle_gap"], result["gap"]), (missed, gap))

    def test_tied_times_in_consecutive_cycles_do_not_exceed_gap(self):
        result = clocks(visit(100, 99), visit(100, 99, 2))
        self.assertEqual(result["elapsed_s"], "0")
        self.assertFalse(result["gap"])

    def test_advanced_is_only_a_stamp_comparison(self):
        for before, after, advanced in ((None, None, False), (None, 90, False), (90, None, False),
                                        (90, 90.0, False), (90, 89, False), (90, 90.001, True),
                                        (90, 110, True), (1, 2, True)):
            with self.subTest(before=before, after=after):
                result = clocks(visit(100, before), visit(101, after, 2))
                self.assertIs(result["advanced"], advanced)
                if after == 110:
                    self.assertEqual(result["age"], "unknown")
                if after == 2:
                    self.assertEqual(result["age"], "stale")

    def test_decimal_precision_and_normalization(self):
        with localcontext() as context:
            context.prec = 2
            result = clocks(visit(1000.07, 900.1), visit(1120.07000001, 1030.07, 2))
            self.assertEqual(result["elapsed_s"], "120.00000001")
            self.assertEqual(result["age_s"], "90.00000001")
            self.assertEqual(result["age"], "stale")
            self.assertTrue(result["gap"])
            result = clocks(visit(1e-8, None), visit(2e-8, 1e-8, 2))
            self.assertEqual((result["elapsed_s"], result["age_s"]), ("0.00000001", "0.00000001"))

    def test_preserves_inputs(self):
        rows = [visit(120, 102), visit(121.10, 105, 2)]
        original = deepcopy(rows)
        result = clocks(*rows)
        self.assertEqual(result["elapsed_s"], "1.1")
        self.assertEqual(rows, original)

    def test_bad_fields(self):
        for changed in (None, {}, visit(100, 1, True), visit(100, 1, 0), visit(100, True),
                        visit(float("nan"), None), visit(100, float("inf")), visit(-1, None),
                        visit(100, "1"), visit(100, Decimal("2")), visit(100, 0)):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                clocks(None, changed)

    def test_reversed_history(self):
        for previous in (visit(102, 100, 1), visit(99, 95, 3)):
            with self.subTest(previous=previous), self.assertRaises(ValueError):
                clocks(previous, visit(101, 100, 2))


if __name__ == "__main__":
    unittest.main()
