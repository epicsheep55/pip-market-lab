"""Synthetic statements only. Run with Python 3.12 -I -S -B."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
import unittest

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from examples import pack, review, sample
from regimes.agreement import validate


def fixture(now=200000):
    source = sample()
    expected = dict(first=0, accepted_index=0, matching=[0, 1], rejected=0, expired=False)
    return [source, sha256(pack(source)).hexdigest(), review(source, now), expected, now]


class Agreement(unittest.TestCase):
    def test_capture_boundary_and_read_only(self):
        case = fixture()
        saved = deepcopy(case)
        self.assertIsNone(validate(*case))
        self.assertEqual(case, saved)

    def test_first_match_at_second_row(self):
        source, _, _, _, now = fixture()
        source["rows"][0]["veto"] = True
        selection = dict(first=1, accepted_index=1, matching=[1], rejected=1, expired=False)
        self.assertIsNone(validate(source, sha256(pack(source)).hexdigest(),
                                   review(source, now, [1]), selection, now))

    def test_no_match_cannot_supply_an_identity_or_expiry(self):
        source, _, _, _, now = fixture()
        for row in source["rows"]:
            row["veto"] = True
        empty = dict(first=None, accepted_index=None, matching=[], rejected=2, expired=False)
        result = review(source, now, [])
        raw = sha256(pack(source)).hexdigest()
        self.assertIsNone(validate(source, raw, result, empty, now))
        for key in ("asset", "pool", "cycle", "at_ms"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(source, raw, dict(result, **{key: 0}), empty, now)
        with self.assertRaises(ValueError):
            validate(source, raw, dict(result, expired=True), dict(empty, expired=True), now)

    def test_expiry_cannot_promote_later_row(self):
        source, raw, _, expected, now = fixture(240000)
        expected.update(expired=True, accepted_index=None)
        result = review(source, now, expired=True)
        self.assertIsNone(validate(source, raw, result, expected, now))
        result.update(accepted_index=1, **{k: source["rows"][1][k]
                      for k in ("asset", "pool", "cycle", "at_ms")})
        with self.assertRaises(ValueError):
            validate(source, raw, result, dict(expected, accepted_index=1), now)

    def test_different_raw_bytes_of_identical_data(self):
        case = fixture()
        case[1] = sha256(pack(case[0]) + b"\n").hexdigest()
        with self.assertRaises(ValueError):
            validate(*case)
        case[2]["snapshot_sha256"] = case[1]
        self.assertIsNone(validate(*case))

    def test_cross_record_despite_same_counts_and_selection(self):
        case = fixture()
        other = deepcopy(case[0])
        other["rows"][1]["cycle"] += 1
        case[2] = review(other, case[4])
        with self.assertRaises(ValueError):
            validate(*case)

    def test_wrong_identity_despite_right_digest(self):
        for key in ("asset", "pool", "cycle", "at_ms"):
            case = fixture()
            case[2][key] = case[0]["rows"][1][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(*case)

    def test_wrong_review_instant_in_both_directions(self):
        for instant in (199999, 200001):
            case = fixture()
            case[2]["reviewed_ms"] = instant
            with self.subTest(instant=instant), self.assertRaises(ValueError):
                validate(*case)
        with self.assertRaises(ValueError):
            validate(*fixture(199999))

    def test_only_exact_statement_fields(self):
        case = fixture()
        for key in case[2]:
            bad = deepcopy(case)
            del bad[2][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(*bad)
        case[2]["live_authority"] = False
        with self.assertRaises(ValueError):
            validate(*case)

    def test_incompatible_review_fields(self):
        for key, value in dict(kind="retained", count=1, first=1, accepted_index=1,
                               matching=[0], rejected=1, expired=True).items():
            case = fixture()
            case[2][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(*case)

    def test_type_swaps_despite_equal_values(self):
        for key, value in dict(count=2.0, first=False, accepted_index=False, matching=[False, True],
                               rejected=False, expired=0, reviewed_ms=200000.0, asset=True,
                               cycle=10.0, pool=2.0, at_ms=140000.0).items():
            case = fixture()
            case[2][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(*case)

    def test_both_parties_making_same_contradictory_claim(self):
        for key, value in (("matching", [0, 0]), ("matching", [1, 0]), ("matching", [0, 2]),
                           ("matching", [False, 1]), ("matching", (0, 1)), ("first", False),
                           ("first", 1), ("accepted_index", 1), ("accepted_index", None),
                           ("expired", 0), ("expired", True), ("rejected", 1), ("rejected", False)):
            case = fixture()
            case[2][key] = case[3][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                validate(*case)

    def test_same_invalid_digest(self):
        for value in (None, "Z"*64, "a"*63, "f"*65, 123):
            case = fixture()
            case[1] = case[2]["snapshot_sha256"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate(*case)

    def test_accepted_source_constraints(self):
        for key, value in (("asset", True), ("pool", -1), ("cycle", None),
                           ("at_ms", 200001), ("i", 1)):
            case = fixture()
            case[0]["rows"][0][key] = value
            case[1] = sha256(pack(case[0])).hexdigest()
            case[2] = review(case[0], case[4])
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(*case)

    def test_malformed_top_level_inputs(self):
        for index in range(5):
            case = fixture()
            case[index] = None
            with self.subTest(index=index), self.assertRaises(ValueError):
                validate(*case)


if __name__ == "__main__":
    unittest.main()
