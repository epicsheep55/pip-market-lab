"""Invented anonymous records only."""
from copy import deepcopy
from decimal import Decimal
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest


spec = spec_from_file_location("ordinal_controls", Path(__file__).with_name("audit.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


def row(i=0, asset=1, pool=2, principal=500_000, **changes):
    return dict({"i":i, "asset":asset, "pool":pool, "principal":principal,
                 "cycle":10+i, "at":100+i}, **changes)


class Identity(unittest.TestCase):
    def reject(self, *records):
        for checker in (audit.validate, audit.index):
            with self.assertRaises(ValueError):
                checker(list(records))

    def test_immediate_predecessor_per_exact_key(self):
        rows = [row(), row(1, principal=750_000), row(2, pool=3), row(3, 4, 5),
                row(4), row(5), row(6, principal=750_000), row(7, pool=3), row(8, 4, 5)]
        before = deepcopy(rows)
        self.assertIsNone(audit.validate(rows))
        self.assertEqual(audit.index(rows), [None, None, None, None, 0, 4, 1, 2, 3])
        self.assertEqual(rows, before)

    def test_principal_boundaries(self):
        self.assertEqual(audit.key(row(principal=1)), (1, 2, 1))
        self.assertEqual(audit.key(row(principal=1_000_000)), (1, 2, 1_000_000))
        for invalid in (False, True, 0, 1_000_001, -1, 500_000.0, "500000", Decimal(1)):
            self.reject(row(principal=invalid))

    def test_ordinal_gaps_and_first_appearance(self):
        self.reject(row(asset=2, pool=1))
        self.reject(row(pool=3))
        self.reject(row(), row(1, asset=4, pool=5))
        self.reject(row(), row(1, asset=3, pool=5))

    def test_identity_cannot_change_roles(self):
        self.reject(row(asset=1, pool=1))
        self.reject(row(), row(1, asset=2, pool=3))
        self.reject(row(), row(1, asset=3, pool=1))
        self.reject(row(), row(1, asset=3, pool=2))

    def test_same_asset_duplicated_under_another_key(self):
        self.reject(row(), row(1, cycle=10, pool=3))
        self.reject(row(), row(1, at=100, principal=750_000))
        self.reject(row(at=100.5), row(1, at=Decimal("100.50"), pool=3))

    def test_distinct_assets_tie(self):
        rows = [row(), row(1, 3, 4, cycle=10, at=100), row(2)]
        self.assertEqual(audit.index(rows), [None, None, 0])

    def test_invalid_types_and_missing_fields(self):
        for field in row():
            incomplete = row()
            del incomplete[field]
            self.reject(incomplete)
            for invalid in (None, True, "1", []):
                malformed = row()
                malformed[field] = invalid
                self.reject(malformed)
        for field in ("asset", "pool", "cycle"):
            self.reject(row(**{field:0}))
            self.reject(row(**{field:1.0}))

    def test_reordering_or_skips(self):
        self.reject(row(1))
        self.reject(row(), row(2))
        self.reject(row(), row(1, 3, 4, cycle=9))
        self.reject(row(), row(1, 3, 4, at=99))

    def test_bad_timestamp(self):
        for value in (float("nan"), float("inf"), Decimal("-Infinity"), Decimal("sNaN"), 0, -1):
            self.reject(row(at=value))

    def test_bad_containers(self):
        for value in (None, "records", (), {}, True):
            with self.assertRaises(ValueError):
                audit.index(value)
            with self.assertRaises(ValueError):
                audit.key(value)
        self.reject(None)


if __name__ == "__main__":
    unittest.main()
