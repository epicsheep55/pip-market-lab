"""Synthetic boundaries only. Run with python -B -I -S test_freshness.py."""
from decimal import Decimal
from pathlib import Path
from runpy import run_path
from unittest import TestCase, main


fresh = run_path(str(Path(__file__).with_name("freshness.py")))["fresh"]
SCAN = 1_800_000_000_000
ROW = dict(at_ms=SCAN, market_ms=SCAN, migration_ms=SCAN)


class FreshnessTests(TestCase):
    def test_scan_and_fixed_review(self):
        row = dict(ROW, market_ms=SCAN - 60_000, migration_ms=SCAN - 59_999)
        original = row.copy()
        self.assertIs(fresh(row, SCAN), True)
        self.assertIs(fresh(row, SCAN + 30_000), True)
        self.assertIs(fresh(row, SCAN + 30_001), False)
        self.assertEqual(row, original)

    def test_scan_age_boundary(self):
        self.assertIs(fresh(ROW, SCAN), True)
        self.assertIs(fresh(ROW, SCAN + 90_000), True)
        self.assertIs(fresh(ROW, SCAN + 90_001), False)
        self.assertIs(fresh(ROW, SCAN - 1), False)

    def test_independent_source_boundaries(self):
        for field in ("market_ms", "migration_ms"):
            with self.subTest(field=field):
                self.assertIs(fresh(ROW | {field: SCAN - 90_000}, SCAN), True)
                self.assertIs(fresh(ROW | {field: SCAN - 90_001}, SCAN), False)
                self.assertIs(fresh(ROW | {field: SCAN - 90_000}, SCAN + 1), False)
                # Even an observation available by review cannot postdate the original scan.
                self.assertIs(fresh(ROW | {field: SCAN + 1}, SCAN + 2), False)
                self.assertIs(fresh(ROW | {field: SCAN + 1}, SCAN), False)

    def test_missing_information(self):
        for row in (None, [], "", {}, False):
            self.assertIs(fresh(row, SCAN), False)
        for field in ROW:
            self.assertIs(fresh({k: v for k, v in ROW.items() if k != field}, SCAN), False)
            self.assertIs(fresh(ROW | {field: None}, SCAN), False)

    def test_invalid_types_even_when_numerically_equal(self):
        # Around epoch zero, True and False compare equal to valid millisecond values.
        for bad in (False, True, None, "1", 1.0, Decimal("1"), Decimal("NaN"), [], {}):
            with self.subTest(value=bad):
                valid = dict.fromkeys(ROW, 0 if bad is False else 1)
                self.assertIs(fresh(valid, bad), False)
                for field in ROW:
                    self.assertIs(fresh(valid | {field: bad}, valid["at_ms"]), False)

    def test_exact_integer_range(self):
        for valid in (0, (1 << 53) - 1):
            self.assertIs(fresh(dict.fromkeys(ROW, valid), valid), True)
        for unsafe in (-1, 1 << 53, 10**100):
            self.assertIs(fresh(dict.fromkeys(ROW, unsafe), unsafe), False)
        self.assertIs(fresh(dict.fromkeys(ROW, 0) | {"market_ms": -1}, 0), False)
        self.assertIs(fresh(dict.fromkeys(ROW, (1 << 53) - 1), 1 << 53), False)


if __name__ == "__main__":
    main()
