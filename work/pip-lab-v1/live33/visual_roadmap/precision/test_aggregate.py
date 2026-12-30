"""Offline aggregate contract tests. All records are synthetic."""

from itertools import product
from pathlib import Path
from runpy import run_path
import unittest


validate = run_path(str(Path(__file__).with_name("aggregate.py")))["validate"]


def example(cycle=17684, reports=2, candidates=3, checked=2, pairs=1):
    return dict(cycle=cycle, reports=reports, candidates=candidates, checked=checked, pairs=pairs)


class AggregateContract(unittest.TestCase):
    def test_absent_vs_zero(self):
        self.assertIsNone(validate(None))
        zero = example(17684, 0, 0, 0, 0)
        self.assertEqual(validate(zero), zero)

    def test_mixed_is_canonical_detached_and_repeatable(self):
        ordered = example()
        reversed_record = dict(reversed(list(ordered.items())))
        out = validate(reversed_record)
        self.assertIs(type(out), dict)
        self.assertEqual(list(out.items()), list(ordered.items()))
        self.assertIsNot(out, reversed_record)
        out["cycle"] = 0
        self.assertEqual(validate(reversed_record), ordered)
        self.assertEqual(list(reversed_record), list(reversed(ordered)))

    def test_release_boundary(self):
        for cycle in (-1, 0, 17682, 17683):
            self.assertIsNone(validate(example(cycle)))
        for cycle in (17684, 17685, 10**30):
            self.assertEqual(validate(example(cycle)), example(cycle))

    def test_wrong_types_are_never_coerced(self):
        class IntegerLike(int):
            pass

        for field in example():
            for bad in (None, False, True, 0.0, 1.0, 17684.0, float("nan"),
                        float("inf"), "1", "17684", [], {}, IntegerLike(example()[field])):
                self.assertIsNone(validate(example() | {field: bad}))

    def test_exact_keys_and_plain_container(self):
        class OtherDict(dict):
            pass

        class OtherKey(str):
            pass

        for invalid in ([], (), "", 1, True, {}, list(example().items()), OtherDict(example())):
            self.assertIsNone(validate(invalid))
        for key in example():
            partial = example()
            value = partial.pop(key)
            self.assertIsNone(validate(partial))
            for substitute in ("extra", key.upper(), key + " ", OtherKey(key), 1):
                self.assertIsNone(validate(partial | {substitute: value}))
        self.assertIsNone(validate(example() | {"extra": 0}))

    def test_all_small_count_combinations(self):
        # Construct all admissible tuples independently by enumerating allowed ranges.
        allowed = {(r, c, k, p) for c in range(7) for r in range(c + 1)
                   for k in range(c + 1) for p in range(k + 1)}
        self.assertEqual(len(allowed), 462)
        for counts in product(range(-1, 8), repeat=4):
            record = example(17684, *counts)
            self.assertEqual(validate(record), record if counts in allowed else None)


if __name__ == "__main__":
    unittest.main()
