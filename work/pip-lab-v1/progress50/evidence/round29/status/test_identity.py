"""Synthetic unit tests. Run this file with Python 3.12 -B -I -S."""
from copy import deepcopy
from itertools import product
from pathlib import Path
from runpy import run_path
import unittest


_identity = run_path(str(Path(__file__).resolve().with_name("identity.py")))
market, validate = _identity["market"], _identity["validate"]


def sample(i=0, **updates):
    row = dict(i=i, asset=31, pool=81, cycle=4, at_ms=100_000 + i,
               market_ms=91_000, migration_ms=92_000, dex="pumpswap",
               confirmed=True, source=True, same_mint=True, same_pool=True,
               covered=True, votes=[], veto=False)
    row.update(updates)
    return row


class IdentityTests(unittest.TestCase):
    def test_noncontiguous_labels_and_multiple_cycles(self):
        rows = [sample(), sample(1, asset=50, pool=90, at_ms=100_000),
                sample(2, cycle=17), sample(3, cycle=21, pool=124)]
        original = deepcopy(rows)
        self.assertIsNone(validate(rows))
        self.assertEqual(rows, original)
        self.assertTrue(all(market(row) for row in rows))

    def test_source_indices(self):
        for rows in ([sample(1)], [sample(False)], [sample(0.0)], [sample(), sample(2, cycle=8)],
                     [sample(), sample(0, cycle=8)], [sample(), sample(True, cycle=8)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                validate(rows)

    def test_records_and_required_keys(self):
        for data in (None, {}, (), [None], [[]], [{}], [dict(sample(), at_ms=[])],
                     [{k:v for k,v in sample().items() if k != "pool"}]):
            with self.subTest(data=data), self.assertRaises(ValueError):
                validate(data)

    def test_exact_label_types(self):
        for field in ("asset", "pool", "cycle"):
            for value in (None, 0, -1, True, False, 1.0, "1", [], {}):
                row = sample(**{field: value})
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        validate([row])
                    if field != "cycle":
                        self.assertFalse(market(row))

    def test_never_reorder_backwards_cycles(self):
        rows = [sample(cycle=12), sample(1, cycle=9, asset=15, pool=38)]
        original = deepcopy(rows)
        with self.assertRaises(ValueError):
            validate(rows)
        self.assertEqual(rows, original)

    def test_duplicate_asset_in_cycle_even_if_market_fails(self):
        for later in (sample(1), sample(1, pool=105), sample(1, source=False)):
            with self.subTest(later=later), self.assertRaises(ValueError):
                validate([sample(), later])

    def test_relabeled_copy(self):
        for fields in ({}, {"cycle": 8}, {"cycle": 9, "pool": 55, "veto": True}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                validate([sample(), dict(sample(), i=1, **fields)])

    def test_pool_reassigned_after_intervening_rows(self):
        with self.assertRaises(ValueError):
            validate([sample(), sample(1, asset=71, pool=92),
                      sample(2, asset=63, pool=81, cycle=7)])

    def test_reuse_in_opposite_roles(self):
        for asset, pool in ((81, 31), (81, 98), (63, 31)):
            with self.subTest(asset=asset, pool=pool), self.assertRaises(ValueError):
                validate([sample(), sample(1, asset=asset, pool=pool, cycle=6)])

    def test_self_pair_rejected_locally(self):
        row = sample(pool=31)
        self.assertIsNone(validate([row, sample(1, asset=72, pool=82)]))
        self.assertFalse(market(row))
        with self.assertRaises(ValueError):
            validate([row, sample(1, cycle=5)])

    def test_each_market_flag_required(self):
        for key in ("confirmed", "source", "same_mint", "same_pool", "covered"):
            missing = sample()
            del missing[key]
            self.assertFalse(market(missing))
            for value in (None, False, 1, "true", [True]):
                with self.subTest(key=key, value=value):
                    self.assertFalse(market(sample(**{key: value})))

    def test_exact_venue(self):
        for venue in ("other", "PumpSwap", "pumpswap ", None, 1):
            self.assertFalse(market(sample(dex=venue)))

    def test_independent_of_ballots_and_freshness(self):
        self.assertTrue(market(sample(votes=[], veto=True, market_ms=0, migration_ms=None)))
        self.assertFalse(market(None))

    def test_two_row_role_combinations(self):
        # Four labels, three cycle relations, and a new or reused scan instant.
        counts = [0, 0]
        for a, b, c, d in product(range(1, 5), repeat=4):
            for cycle, at in product((3, 4, 5), (100_000, 100_001)):
                pair = [sample(asset=a, pool=b), sample(1, asset=c, pool=d, cycle=cycle, at_ms=at)]
                original = deepcopy(pair)
                allowed = (cycle >= 4 and (a != c or (cycle != 4 and at != 100_000))
                           and a != d and b != c and (b != d or a == c))
                if allowed:
                    self.assertIsNone(validate(pair))
                else:
                    with self.assertRaises(ValueError):
                        validate(pair)
                self.assertEqual(original, pair)
                self.assertEqual([market(row) for row in pair], [a != b, c != d])
                counts[allowed] += 1
        self.assertEqual(counts, [1164, 372])


if __name__ == "__main__":
    unittest.main()
