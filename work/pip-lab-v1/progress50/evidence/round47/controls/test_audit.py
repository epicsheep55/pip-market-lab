"""Blind, invented observations only. No retained snapshots or market data."""
from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest


spec = spec_from_file_location("round47_controls", Path(__file__).with_name("audit.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


def row(i=0, **changes):
    at = 200_000 + i * 10_000
    r = dict(i=i, at_ms=at, cycle=12+i, asset=1, pool=2, dex="pumpswap",
             confirmed=True, source=True, covered=True, same_mint=True, same_pool=True,
             market_ms=at-1000, migration_ms=at-2000, veto=False,
             votes=[dict(agent=role, vote="YES")
                    for role in ("RUG_GUARD", "MACRO_CHIEF", "MIGRATION")])
    r.update(changes)
    return r


class FirstObservation(unittest.TestCase):
    def reject(self, *rows):
        with self.assertRaises(ValueError):
            audit.validate(list(rows))

    def test_shared_example(self):
        first, second = audit.example()
        self.assertEqual([first["at_ms"], second["at_ms"]], [920_000, 1_000_000])
        for r in (first, second):
            self.assertEqual((r["asset"], r["pool"]), (1, 2))
            self.assertEqual((r["market_ms"], r["migration_ms"]), (910_000, 910_000))
        self.assertNotEqual(first["cycle"], second["cycle"])
        self.assertIs(first["veto"], True)
        self.assertIs(second["veto"], False)
        self.assertIn(dict(agent="MACRO_CHIEF", vote="NO"), first["votes"])
        self.assertIs(audit.validate([first, second]), second)
        second["market_ms"] -= 1
        self.reject(first, second)

    def test_first_match_unchanged(self):
        records = [row(veto=True), row(1), row(2)]
        before = deepcopy(records)
        self.assertIs(audit.validate(records), records[1])
        self.assertEqual(records, before)

    def test_later_fresher_row_does_not_displace_first(self):
        records = [row(market_ms=110_000, migration_ms=110_000), row(1)]
        self.assertIs(audit.validate(records), records[0])

    def test_both_clocks_required_at_scan(self):
        for name in ("market_ms", "migration_ms"):
            for t in (109_999, 200_001, None):
                with self.subTest(name=name, t=t):
                    self.reject(row(**{name:t}))
                    self.assertEqual(audit.validate([row(**{name:t}), row(1)])["i"], 1)

    def test_reject_malformed_even_after_selection(self):
        for field, bad in (("at_ms", True), ("migration_ms", 1.2), ("market_ms", 0),
                           ("asset", True), ("veto", 0), ("i", True), ("same_pool", 1)):
            with self.subTest(field=field):
                malformed = row(1)
                malformed[field] = bad
                self.reject(row(), malformed)

    def test_market_checks(self):
        for field in ("confirmed", "covered", "source", "same_pool", "same_mint"):
            with self.subTest(field=field):
                self.reject(row(**{field:False}))
        self.reject(row(pool=1))
        self.reject(row(dex="other"))
        self.reject(row(veto=True))

    def test_each_vote_required(self):
        for who in range(3):
            for choice in ("NO", "ABSTAIN"):
                r = row()
                r["votes"][who]["vote"] = choice
                self.reject(r)
            r = row()
            r["votes"].pop(who)
            self.reject(r, row(1))

    def test_malformed_votes_never_skipped(self):
        r = row(1, veto=True)
        r["votes"][2] = r["votes"][0]
        self.reject(row(), r)
        r = row()
        r["votes"][1]["vote"] = "yes"
        self.reject(r, row(1))
        r = row()
        r["votes"][1]["agent"] = "REPLACEMENT"
        self.reject(r, row(1))

    def test_missing_row_or_substitution(self):
        self.reject()
        self.reject(row(1))
        self.reject(row(), row(2))
        self.reject(row(1), row())
        self.reject(row(selected=1), row(1))
        r = row()
        del r["same_pool"]
        self.reject(r, row(1))

    def test_duplicate_or_conflicting_market(self):
        self.reject(row(), row(1, cycle=12, pool=3))
        self.reject(row(), row(1, at_ms=200_000))
        self.reject(row(), row(1, asset=3, pool=2))
        self.reject(row(), row(1, asset=2, pool=3))
        self.reject(row(), row(1, asset=3, pool=1))

    def test_distinct_tied_rows_keep_order(self):
        rows = [row(), row(1, at_ms=200_000, market_ms=199_000,
                            migration_ms=199_000, asset=3, pool=4, cycle=12)]
        self.assertIs(audit.validate(rows), rows[0])

    def test_reversed_cycle_or_clock(self):
        self.reject(row(), row(1, cycle=11))
        self.reject(row(), row(1, at_ms=199_999))


if __name__ == "__main__":
    unittest.main()
