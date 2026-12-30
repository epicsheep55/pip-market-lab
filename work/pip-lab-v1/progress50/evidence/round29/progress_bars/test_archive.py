"""Python 3.12 -B -I -S test_archive.py. All mutations stay in memory."""
from decimal import Decimal
from pathlib import Path
from runpy import run_path
import unittest


archive = run_path(str(Path(__file__).with_name("archive.py")))
raw = {k: (archive["_ROOT"] / path).read_bytes() for k, path in archive["_FILES"].items()}


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.rows = archive["_read"](raw["rows"])

    def test_sealed_negative_control(self):
        result = archive["historical"]()
        self.assertEqual(result, dict(observations=41, mature=38, qualifying=0,
                                      selected=None, verified_trades=0, live_authority=False))
        self.assertIs(result["live_authority"], False)
        self.assertIs(type(result["verified_trades"]), int)

    def test_reconcile_independent_counts(self):
        counts, coverage = archive["_count"](self.rows)
        self.assertEqual(counts, dict(count=41, mature=38, mature_distinct_pools=11,
                                      mature_distinct_pairs=11, vetoes=41, mature_vetoes=38,
                                      rejected=41, failed_market=3, failed_votes_or_veto=38,
                                      qualifying_count=0))
        self.assertEqual(coverage["max_gap_seconds"], Decimal("36.6776238"))

    def test_every_changed_seal_or_file_is_rejected(self):
        for name, content in raw.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                archive["_verify"](raw | {name: content + b" "})

    def test_edited_projection_is_rejected(self):
        altered = raw["rows"].replace(b'"macro": false', b'"macro": true', 1)
        self.assertNotEqual(altered, raw["rows"])
        with self.assertRaises(ValueError):
            archive["_verify"](raw | {"rows": altered})

    def test_duplicate_json_flags_and_nonfinite_numbers(self):
        for blob in (b'[{"veto":false,"veto":true}]', b'{"at":NaN}', b'{"at":Infinity}'):
            with self.assertRaises(ValueError):
                archive["_read"](blob)

    def test_flags_require_booleans_even_when_equal_to_integers(self):
        for key in archive["_FLAGS"]:
            for bad in (int(self.rows[0][key]), None, "true"):
                changed = [self.rows[0] | {key: bad}] + self.rows[1:]
                with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                    archive["_count"](changed)

    def test_repeated_identity_in_one_cycle_is_rejected(self):
        self.rows[1]["asset"] = self.rows[0]["asset"]
        with self.assertRaisesRegex(ValueError, "identity"):
            archive["_count"](self.rows)

    def test_identity_and_index_are_strictly_typed(self):
        for key in ("i", "cycle", "asset", "pool"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                archive["_count"]([self.rows[0] | {key: False}] + self.rows[1:])

    def test_migration_age_boundary_and_reversal(self):
        first = self.rows[0]
        first["migration_at"] = first["at"] - 90
        self.assertEqual(archive["_count"](self.rows)[0]["mature"], 38)
        for delta in (Decimal("90.0000001"), Decimal("-0.0000001")):
            first["migration_at"] = first["at"] - delta
            with self.assertRaises(ValueError):
                archive["_count"](self.rows)

    def test_reordered_duplicate_or_partial_sample(self):
        for bad in (self.rows[::-1], self.rows[1:], self.rows + [self.rows[-1]]):
            with self.assertRaises(ValueError):
                archive["_count"](bad)
        self.rows[1]["at"] = self.rows[0]["at"]
        with self.assertRaises(ValueError):
            archive["_count"](self.rows)

    def test_no_manufactured_pass_or_changed_veto(self):
        for change in (dict(macro=True, veto=False), dict(veto=False), dict(rug=False),
                       dict(migration=False), dict(macro=True), dict(confirmed=False)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                archive["_count"]([self.rows[0] | change] + self.rows[1:])

    def test_type_confusion_in_receipts(self):
        for key, value, expected in (("confirmed", 0, False), ("trades", False, 0),
                                     ("selected", 0, None), ("qualifying", {}, [])):
            with self.assertRaises(ValueError):
                archive["_match"]({key: value}, **{key: expected})


if __name__ == "__main__":
    unittest.main()
