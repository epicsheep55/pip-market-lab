"""Only invented items. Python 3.12 -B -I -S test_audit.py."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest


jumps = run_path(str(Path(__file__).with_name("audit.py")))["jumps"]
KEYS = ("all", "first", "repeat", "refresh", "material", "unverified", "unchanged",
        "unknown", "gap", "usable", "approved", "size_switch", "freshness", "approval",
        "sizing", "route", "safety", "other")


def item(i, prior=None, kind="first", **changes):
    return dict(i=i, prior=prior, kind=kind, unknown=False, gap=False,
                usable=False, approved=False, size_switch=False, topics=[]) | changes


class JumpTests(unittest.TestCase):
    def test_empty_and_independent_lists(self):
        result = jumps([])
        self.assertEqual(tuple(result), KEYS)
        self.assertEqual(result, {key: [] for key in KEYS})
        self.assertEqual(len({id(v) for v in result.values()}), len(KEYS))

    def test_overlap_carries_original_ids_without_mutation(self):
        items = [
            item(0, source_detail="unchanged"),
            item(1, unknown=True),
            item(2, 0, "refresh", gap=True, topics=["freshness"]),
            item(3, 1, "material", topics=["sizing", "route", "approval"], size_switch=True),
            item(4, 2, "unverified", gap=True, unknown=True, topics=["safety", "other"]),
            item(5, 3, "unchanged"),
            item(6, 5, "material", usable=True, approved=True, topics=["approval", "route"])]
        saved = deepcopy(items)
        result = jumps(items)
        self.assertEqual(items, saved)
        self.assertEqual(result, dict(
            all=[0, 1, 2, 3, 4, 5, 6], first=[0, 1], repeat=[2, 3, 4, 5, 6],
            refresh=[2], material=[3, 6], unverified=[4], unchanged=[5], unknown=[1, 4],
            gap=[2, 4], usable=[6], approved=[6], size_switch=[3], freshness=[2],
            approval=[3, 6], sizing=[3], route=[3, 6], safety=[4], other=[4]))
        for indices in result.values():
            self.assertEqual(indices, sorted(set(indices)))

    def test_size_switch_can_start_its_own_track(self):
        rows = [item(0), item(1, size_switch=True, topics=["sizing"]),
                item(2, 0, "material", size_switch=True, topics=["sizing", "freshness"])]
        target = jumps(rows)
        self.assertEqual(target["first"], [0, 1])
        self.assertEqual(target["repeat"], [2])
        self.assertEqual(target["size_switch"], [1, 2])

    def test_bad_container_or_missing_marker(self):
        for bad in (None, {}, (), [None], [1], [dict()]):
            with self.assertRaises(ValueError):
                jumps(bad)
        first = item(0)
        for key in first:
            with self.subTest(key=key), self.assertRaises(ValueError):
                jumps([{k: v for k, v in first.items() if k != key}])

    def test_repeated_or_reordered_source_ids(self):
        for bad in ([item(1)], [item(0), item(0)], [item(0), item(2)],
                    [item(1), item(0)], [item(False)], [item(0.0)]):
            with self.assertRaises(ValueError):
                jumps(bad)

    def test_invalid_previous_reference_or_kind(self):
        for prior in (-1, 1, 2, False, 0.0, None):
            with self.assertRaises(ValueError):
                jumps([item(0), item(1, prior, "unchanged")])
        for kind in ("first", "approved", "repeat", "other", [], None):
            with self.assertRaises(ValueError):
                jumps([item(0), item(1, 0, kind)])

    def test_invalid_topics_and_boolean_substitutions(self):
        for topics in ("route", ("route",), ["safety", "safety"], ["approved"], [[]], None):
            with self.assertRaises(ValueError):
                jumps([item(0, topics=topics)])
        for key in ("unknown", "gap", "usable", "approved", "size_switch"):
            for bad in (None, 1, 0, "false"):
                with self.subTest(key=key, value=bad), self.assertRaises(ValueError):
                    jumps([item(0, **{key: bad})])

    def test_conflicting_repeat_markers(self):
        for key in ("unknown", "approved", "usable", "size_switch"):
            with self.assertRaises(ValueError):
                jumps([item(0), item(1, 0, "refresh", **{key: True})])
        with self.assertRaises(ValueError):
            jumps([item(0), item(1, 0, "unchanged", size_switch=True)])


if __name__ == "__main__":
    unittest.main()
