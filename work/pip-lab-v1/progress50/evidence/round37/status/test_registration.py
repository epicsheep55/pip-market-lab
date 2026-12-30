"""Synthetic structural checks only. Run directly with Python 3.12 -B -I -S."""
from copy import deepcopy
from itertools import combinations, permutations
from pathlib import Path
from runpy import run_path
import unittest


validate = run_path(str(Path(__file__).resolve().with_name("registration.py")))["validate"]
REFS = ("rule", "profile", "source", "review")
TIMES = ("frozen", "start", "end")


def sample():
    return dict(rule="a" * 64, profile="b" * 64, source="c" * 64, review="d" * 64,
                frozen="2028-02-28T23:59:59Z", start="2028-02-29T00:00:00Z", end="2028-02-29T00:00:01Z")


class RegistrationTests(unittest.TestCase):
    def test_adjacent_seconds_across_leap_day(self):
        spec = sample()
        before = deepcopy(spec)
        self.assertIs(validate(spec), True)
        self.assertEqual(spec, before)

    def test_order_of_fields_does_not_matter(self):
        self.assertIs(validate(dict(reversed(list(sample().items())))), True)

    def test_supported_year_boundaries_and_hex_digits(self):
        spec = dict(sample(), frozen="0001-01-01T00:00:00Z", end="9999-12-31T23:59:59Z",
                    rule="0123456789abcdef" * 4)
        self.assertIs(validate(spec), True)

    def test_missing_fields(self):
        for key in sample():
            spec = sample()
            del spec[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(spec)

    def test_extra_fields_including_placeholders(self):
        for key in ("ticket", "tickets", "status", "outcome", "outcomes", "extra", 0):
            spec = sample()
            spec[key] = None
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(spec)

    def test_wrong_name_same_size(self):
        spec = sample()
        spec["ticket"] = spec.pop("review")
        with self.assertRaises(ValueError):
            validate(spec)

    def test_non_objects(self):
        for value in (None, True, 0, "spec", list(sample()), tuple(sample()), set(sample())):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate(value)

    def test_all_pairs_of_reused_references(self):
        for a, b in combinations(REFS, 2):
            spec = sample()
            spec[b] = spec[a]
            with self.subTest(a=a, b=b), self.assertRaises(ValueError):
                validate(spec)

    def test_only_lowercase_ascii_sha256(self):
        for key in REFS:
            for value in ("a" * 63, "a" * 65, "A" * 64, "g" * 64, "０" * 64,
                          "a" * 64 + "\n", " " + "a" * 63, None, True, 1, b"a" * 64, [], {}):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    validate(dict(sample(), **{key: value}))

    def test_no_equal_times(self):
        for earlier, later in combinations(TIMES, 2):
            spec = sample()
            spec[later] = spec[earlier]
            with self.subTest(earlier=earlier, later=later), self.assertRaises(ValueError):
                validate(spec)

    def test_all_reversed_orders(self):
        spec = sample()
        for order in permutations(TIMES):
            if order != TIMES:
                changed = {key: spec[other] for key, other in zip(TIMES, order)}
                with self.subTest(order=order), self.assertRaises(ValueError):
                    validate(dict(spec, **changed))

    def test_exact_utc_spelling(self):
        spec = dict(sample(), frozen="2026-01-01T00:00:00Z", end="2030-01-01T00:00:00Z")
        for stamp in ("2028-02-29", "2028-02-29 00:00:00Z", "2028-02-29T00:00Z",
                      "2028-02-29T00:00:00", "2028-02-29T00:00:00+00:00", "2028-02-29T00:00:00.000Z",
                      "2028-02-29T00:00:00z", "2028-02-29T00:00:00Z\n", "2028-2-29T00:00:00Z",
                      "２０２８-02-29T00:00:00Z", "20280229T000000Z", None, [], True, 0):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                validate(dict(spec, start=stamp))

    def test_impossible_calendar_instants(self):
        spec = dict(sample(), frozen="2026-01-01T00:00:00Z", end="2030-01-01T00:00:00Z")
        for stamp in ("2027-02-29T00:00:00Z", "2028-04-31T00:00:00Z", "2028-13-01T00:00:00Z",
                      "2028-01-01T24:00:00Z", "2028-01-01T12:60:00Z", "2028-01-01T12:00:60Z"):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                validate(dict(spec, start=stamp))


if __name__ == "__main__":
    unittest.main()
