"""Invented interleaved tracks only."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest


annotate = run_path(str(Path(__file__).with_name("audit.py")))["annotate"]


def example():
    # The second size resumes its own history. The first size's return is
    # material even though the evidence fields did not change that time.
    visits = [
        (1, 2, 50, None, "first", []),
        (1, 3, 50, None, "first", []),
        (1, 2, 50, 0, "refresh", ["migration_at"]),
        (2, 2, 50, None, "first", []),
        (1, 2, 50, 2, "material", ["veto", "migration_at"]),
        (1, 3, 50, 1, "material", ["reason"]),
        (1, 2, 75, None, "first", []),
        (1, 2, 75, 6, "refresh", ["migration_at"]),
        (1, 2, 50, 4, "material", []),
        (1, 2, 50, 8, "unverified", ["migration_at"]),
        (1, 2, 50, 9, "unverified", []),
        (1, 2, 50, 10, "material", ["verified"]),
        (1, 2, 50, 11, "unchanged", []),
        (1, 2, 75, 7, "material", []),
        (2, 2, 50, 3, "unchanged", []),
        (1, 3, 50, 5, "unchanged", []),
    ]
    rows, items = [], []
    for i, (asset, pool, principal, prior, kind, changed) in enumerate(visits):
        rows.append(dict(i=i, asset=asset, pool=pool, principal=principal))
        items.append(dict(i=i, prior=prior, kind=kind, changed=changed))
    return rows, items


class EarlierLinks(unittest.TestCase):
    def setUp(self):
        self.rows, self.items = example()

    def test_no_changes_to_inputs_and_one_result_per_visit(self):
        saved = deepcopy((self.rows, self.items))
        result = annotate(self.rows, self.items)
        self.assertEqual(saved, (self.rows, self.items))
        self.assertEqual(len(result), len(self.rows))
        for pair in result:
            self.assertEqual(set(pair), {"prior_change", "prior_material"})

    def test_material_and_refresh_links_are_distinct(self):
        result = annotate(self.rows, self.items)
        self.assertEqual(result[2], dict(prior_change=None, prior_material=None))
        self.assertEqual(result[4], dict(prior_change=2, prior_material=None))
        self.assertEqual(result[8], dict(prior_change=4, prior_material=4))
        self.assertEqual(result[9], dict(prior_change=4, prior_material=8))

    def test_unverified_repeat_keeps_both_paths(self):
        result = annotate(self.rows, self.items)
        self.assertEqual(result[10], dict(prior_change=9, prior_material=8))
        self.assertEqual(result[11], result[10])
        self.assertEqual(result[12], dict(prior_change=11, prior_material=11))

    def test_other_asset_pool_and_size_are_isolated(self):
        result = annotate(self.rows, self.items)
        self.assertEqual(result[6], dict(prior_change=None, prior_material=None))
        self.assertEqual(result[13], dict(prior_change=7, prior_material=None))
        self.assertEqual(result[14], dict(prior_change=None, prior_material=None))
        self.assertEqual(result[15], dict(prior_change=5, prior_material=5))

    def test_independent_backward_search(self):
        result = annotate(self.rows, self.items)
        for i, row in enumerate(self.rows):
            earlier = [j for j in reversed(range(i))
                       if all(row[k] == self.rows[j][k] for k in ("asset", "pool", "principal"))]
            changed = next((j for j in earlier if self.items[j]["changed"]), None)
            material = next((j for j in earlier if self.items[j]["kind"] == "material"), None)
            self.assertEqual(result[i], dict(prior_change=changed, prior_material=material))

    def test_prefix_stability_no_future_or_self_links(self):
        result = annotate(self.rows, self.items)
        for end in range(len(self.items) + 1):
            self.assertEqual(annotate(self.rows[:end], self.items[:end]), result[:end])
        for i, item in enumerate(result):
            self.assertTrue(all(j is None or j < i for j in item.values()))

    def test_wrong_key_stale_duplicate_or_future_link_fails(self):
        for prior in (None, False, 0, 1, 3, 4.0, 7, 8, 9, -1):
            items = deepcopy(self.items)
            items[8]["prior"] = prior
            with self.subTest(prior=prior), self.assertRaises(ValueError):
                annotate(self.rows, items)

    def test_boolean_is_not_row_zero(self):
        self.items[2]["prior"] = False
        with self.assertRaises(ValueError):
            annotate(self.rows, self.items)

    def test_index_and_length_fail_closed(self):
        with self.assertRaises(ValueError):
            annotate(self.rows, self.items[:-1])
        with self.assertRaises(ValueError):
            annotate(self.rows[::-1], self.items[::-1])
        for seq in (self.rows, self.items):
            prev = seq[1]["i"]
            seq[1]["i"] = True
            with self.assertRaises(ValueError):
                annotate(self.rows, self.items)
            seq[1]["i"] = prev

    def test_bad_kind_missing_fields_and_ambiguous_differences(self):
        for values in (dict(kind="first"), dict(kind="other"), dict(changed="state"),
                       dict(changed=["a", "a"]), dict(changed=[False])):
            items = deepcopy(self.items)
            items[4].update(values)
            with self.subTest(values=values), self.assertRaises(ValueError):
                annotate(self.rows, items)
        del self.rows[4]["principal"]
        with self.assertRaises(ValueError):
            annotate(self.rows, self.items)
