"""Anonymous projection and synthetic gate cases only."""
import json
import unittest
from decimal import Decimal
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

spec = spec_from_file_location("controls_window", Path(__file__).with_name("audit.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


def row(i=0, **changes):
    stamp = audit.START + i*100
    r = dict(i=i, cycle=i+1, at=stamp, asset=1, pool=2, migration_at=stamp-90,
             dex=True, source=True, confirmed=True, covered=True, same_mint=True, same_pool=True,
             migration=True, rug=True, macro=True, veto=False)
    return {**r, **changes}


def sequence():
    return [row(i, macro=False, veto=True) for i in range(18)] + [
        row(18, at=audit.END-1, migration_at=audit.END-90, macro=False, veto=True)]


class Market(unittest.TestCase):
    def test_sealed_result(self):
        result = audit.proof()
        self.assertEqual(result, json.loads(json.dumps(result)))
        self.assertEqual((result["observations"], result["verified_market"],
                          result["preliminary"]), (179, 144, 37))
        self.assertEqual((result["macro_yes"], result["both_risk_yes"], result["vetoes"],
                          result["qualifying"], result["first"]), (0, 0, 179, 0, None))

    def test_all_market_flags_required(self):
        for name in audit.MARKET:
            for value in (False, 1, None):
                with self.subTest(name=name, value=value):
                    self.assertFalse(audit._qualifies(row(**{name: value})))

    def test_migration_age_limits(self):
        self.assertTrue(audit._qualifies(row()))
        self.assertTrue(audit._qualifies(row(migration_at=audit.START)))
        for age in (Decimal("90.000001"), Decimal("-0.000001")):
            self.assertFalse(audit._qualifies(row(migration_at=audit.START-age)))
        for bad in (None, False, Decimal("NaN"), "unknown"):
            self.assertFalse(audit._qualifies(row(migration_at=bad)))

    def test_distinct_identity(self):
        for bad in (1, False, 0, None):
            self.assertFalse(audit._market(row(pool=bad)))

    def test_inspection_is_not_circular(self):
        for macro, veto in ((False, False), (True, True), (False, True)):
            candidate = row(macro=macro, veto=veto)
            self.assertTrue(audit._preliminary(candidate))
            self.assertFalse(audit._qualifies(candidate))
        self.assertTrue(audit._qualifies(row()))

    def test_incomplete_records_fail_closed(self):
        for missing in audit.MARKET + audit.VOTES + ("at", "migration_at", "asset", "pool"):
            records = sequence()
            del records[0][missing]
            with self.subTest(field=missing), self.assertRaises(ValueError):
                audit._audit(records)
        for k in ("migration", "rug", "macro"):
            self.assertFalse(audit._qualifies(row(**{k: False})))
        self.assertFalse(audit._qualifies(row(veto=0)))

    def test_first_qualifying_record_only(self):
        records = sequence()
        records[3] = row(3, veto=True)
        records[4], records[6] = row(4), row(6)
        result = audit._audit(records)
        self.assertEqual((result["first"], result["qualifying"]), (4, 2))

    def test_gap_or_exclusive_end(self):
        for changed in ([row(1, at=audit.START+121)], [row(1, at=audit.END)]):
            records = sequence()
            records[1:2] = changed
            with self.assertRaises(ValueError):
                audit._audit(records)

    def test_duplicate_cycle_identity(self):
        records = sequence()
        records[1]["cycle"] = records[0]["cycle"]
        with self.assertRaises(ValueError):
            audit._audit(records)

    def test_changed_source_withholds_result(self):
        with patch.object(Path, "read_bytes", return_value=b"replacement"), self.assertRaises(ValueError):
            audit.proof()


if __name__ == "__main__":
    unittest.main()
