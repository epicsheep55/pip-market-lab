"""Synthetic feed only. Run Python 3.12 -B -I -S test_audit.py."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest


check = run_path(str(Path(__file__).with_name("audit.py")))["check"]


def row(i, asset=11, **kwargs):
    example = dict(i=i, cycle=5+i, asset=asset, pool=asset+1, principal=500000,
                   at=1000+i, migration_at=990, dex=True, confirmed=True, source=True,
                   same_mint=True, same_pool=True, covered=True, migration=True,
                   rug=True, macro=False, veto=True, quote=False, quote_reason="safety",
                   macro_reason="route_safety", inferred="route_safety", base=10000,
                   impact_kind=None, band=None, side=None, route_also=False,
                   exit_skipped=False, fee=10000, amount=None, back=None,
                   threshold=495000, ceiling=None)
    return example | kwargs


def group(*ids, prior=None, state="veto", changed=()):
    return dict(first=ids[0], last=ids[-1], indices=list(ids), count=len(ids),
                prior=prior, state=state, changed=list(changed))


def track(asset, *groups):
    return dict(asset=asset, pool=asset+1, principal=500000, groups=list(groups))


def example():
    return dict(version=1, rows=[row(0), row(1, asset=21, cycle=5), row(2, cycle=6), row(3, cycle=7)],
                groups=[group(0), group(1), group(2, 3, prior=0)],
                tracks=[track(11, group(0, 2, 3)), track(21, group(1))],
                totals=dict(rows=4, groups=3, joined=1))


def single(record, state):
    return dict(version=1, rows=[record], groups=[group(0, state=state)],
                tracks=[track(11, group(0, state=state))], totals=dict(rows=1, groups=1, joined=0))


class FeedTests(unittest.TestCase):
    def test_empty_has_no_denominator(self):
        self.assertIsNone(check(dict(version=1, rows=[], groups=[], tracks=[],
                                     totals=dict(rows=0, groups=0, joined=0))))

    def test_selected_track_preserves_global_ids_and_prior(self):
        model = example()
        original = deepcopy(model)
        self.assertIsNone(check(model))
        self.assertEqual(model, original)
        model["tracks"][0]["groups"][0]["indices"] = [0, 1, 3]
        with self.assertRaises(ValueError):
            check(model)

    def test_standalone_null_clock_and_priority_states(self):
        for state, changes in (("unknown", dict(migration_at=None)),
                               ("unknown", dict(migration_at=909)),
                               ("review", dict(veto=False)),
                               ("approved", dict(macro=True, veto=False)),
                               ("usable", dict(quote=True, amount=500000, back=490000, ceiling=7500))):
            with self.subTest(state=state):
                self.assertIsNone(check(single(row(0, **changes), state)))

    def test_quote_does_not_erase_raw_changes(self):
        second = row(1, quote=True, amount=500000, back=480000, ceiling=2500)
        change = group(1, prior=0, state="usable", changed=("quote", "amount", "back", "ceiling"))
        model = dict(version=1, rows=[row(0), second], groups=[group(0), change],
                     tracks=[track(11, group(0), deepcopy(change))], totals=dict(rows=2, groups=2, joined=0))
        self.assertIsNone(check(model))
        change["changed"].remove("back")
        with self.assertRaises(ValueError):
            check(model)

    def test_visible_freshness_transition(self):
        second = row(1, at=1080.001)
        change = group(1, prior=0, state="unknown", changed=("freshness",))
        model = dict(version=1, rows=[row(0), second], groups=[group(0), change],
                     tracks=[track(11, group(0), deepcopy(change))], totals=dict(rows=2, groups=2, joined=0))
        self.assertIsNone(check(model))
        change["changed"] = []
        with self.assertRaises(ValueError):
            check(model)

    def test_prior_and_cycle_and_gap_boundaries(self):
        for change in (dict(at=1002), dict(at=1001), dict(at=1122.001),
                       dict(at=1080.001), dict(cycle=8), dict(cycle=6),
                       dict(at="1003"), dict(migration_at=None), dict(migration_at=991)):
            model = example()
            model["rows"][3].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(model)
        for previous in (None, False, 1, 2):
            model = example()
            model["groups"][2]["prior"] = previous
            with self.assertRaises(ValueError):
                check(model)

    def test_no_concealed_decisions(self):
        for change in (dict(veto=False), dict(quote=True), dict(confirmed=False),
                       dict(dex=False), dict(fee=11000), dict(amount=0),
                       dict(route_also=0), dict(asset=12), dict(principal=750000)):
            model = example()
            model["rows"][3].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(model)
        for state in ("changed", "approved", "unknown", "review", "usable", "trade"):
            model = example()
            model["groups"][2]["state"] = state
            with self.assertRaises(ValueError):
                check(model)

    def test_not_double_counted_and_strict_integer_ids(self):
        for path, key, value in (((), "version", True), (("totals",), "rows", 8),
                                 (("totals",), "groups", 5), (("totals",), "joined", True),
                                 (("rows", 0), "i", False), (("groups", 0), "count", True),
                                 (("groups", 2), "first", 1), (("groups", 2), "last", 2),
                                 (("groups", 2), "indices", [2, 2, 3])):
            changed = example()
            block = changed
            for part in path:
                block = block[part]
            block[key] = value
            with self.assertRaises(ValueError):
                check(changed)

    def test_all_tracks_once_in_original_order(self):
        for positions in ([1, 0], [0, 0], [1], []):
            model = example()
            model["tracks"] = [model["tracks"][p] for p in positions]
            with self.assertRaises(ValueError):
                check(model)

    def test_no_authority_or_credit_fields_at_any_level(self):
        with self.assertRaises(ValueError):
            check(single(row(0, inferred={"live_authority": True}), "veto"))
        for path in ((), ("rows", 0), ("groups", 0), ("tracks", 0), ("totals",),
                     ("tracks", 0, "groups", 0)):
            for key in ("live_authority", "verified_trades", "approved", "official_credit"):
                model = example()
                target = model
                for part in path:
                    target = target[part]
                target[key] = True
                with self.assertRaises(ValueError):
                    check(model)


if __name__ == "__main__":
    unittest.main()
