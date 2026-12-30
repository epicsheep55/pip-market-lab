"""Synthetic linkage tests only. No ballot, approval, status or quote reader."""
from copy import deepcopy
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from runpy import run_path
import unittest


matched = run_path(str(Path(__file__).resolve().with_name("identity.py")))["matched"]


def ref(name):
    return sha256(("synthetic example " + name).encode("ascii")).hexdigest()


def links():
    market = dict(snapshot_ref=ref("snapshot"), cycle=1, i=0, asset=1, pool=7,
                  at_ms=123_456, profile="screen74")
    pair = dict(market, pair_ref=ref("pair"), buy_ref=ref("buy"), sale_ref=ref("sale"),
                principal=500_000, buy_minimum=257, sale_input=257, sale_minimum=9,
                requested_bps=74)
    return market, pair


class IdentityTests(unittest.TestCase):
    def test_structural_match_only(self):
        market, pair = links()
        market["extra"] = "observation data"
        pair["extra"] = {"ignored": "other checks"}
        before = deepcopy((market, pair))
        self.assertIs(matched(market, pair), True)
        self.assertEqual((market, pair), before)

    def test_missing_required_fields(self):
        market, pair = links()
        for index, record in enumerate((market, pair)):
            for key in record:
                args = links()
                del args[index][key]
                with self.subTest(side=index, key=key):
                    self.assertIs(matched(*args), False)

    def test_mismatched_row_or_snapshot(self):
        market, pair = links()
        for key, changed in dict(snapshot_ref=ref("other"), cycle=4, i=1, asset=3,
                                 pool=8, at_ms=123_457, profile="screen75").items():
            with self.subTest(key=key):
                self.assertIs(matched(dict(market, **{key: changed}), pair), False)
                self.assertIs(matched(market, dict(pair, **{key: changed})), False)

    def test_matching_invalid_metadata(self):
        market, pair = links()
        for change in (dict(profile="screen75"), dict(profile="SCREEN74"), dict(profile="screen74 "),
                       dict(asset=7), dict(pool=1), dict(i=-1), dict(cycle=0), dict(at_ms=0),
                       dict(asset=-1), dict(pool=0), dict(snapshot_ref="same")):
            with self.subTest(change=change):
                self.assertIs(matched(dict(market, **change), dict(pair, **change)), False)

    def test_swapped_market_labels(self):
        market, pair = links()
        self.assertIs(matched(market, dict(pair, asset=market["pool"], pool=market["asset"])), False)

    def test_no_numeric_aliases(self):
        market, pair = links()
        for key in ("i", "asset", "pool", "cycle", "at_ms"):
            for value in (bool(market[key]), float(market[key]), str(market[key]), None, []):
                with self.subTest(key=key, value=value):
                    self.assertIs(matched(dict(market, **{key: value}), pair), False)
                    self.assertIs(matched(market, dict(pair, **{key: value})), False)

    def test_exact_positive_atomic_amounts(self):
        market, pair = links()
        for key in ("principal", "requested_bps", "buy_minimum", "sale_input", "sale_minimum"):
            for value in (False, True, 0, -1, None, float(pair[key]), str(pair[key]), {}):
                with self.subTest(key=key, value=value):
                    self.assertIs(matched(market, dict(pair, **{key: value})), False)
        for value in (True, 1.0, "1", -1, 0):
            self.assertIs(matched(market, dict(pair, buy_minimum=value, sale_input=value)), False)
        self.assertIs(matched(market, dict(pair, buy_minimum=1, sale_input=1, sale_minimum=1)), True)

    def test_nearby_amounts_and_tolerance(self):
        market, pair = links()
        for key in ("principal", "requested_bps", "buy_minimum", "sale_input"):
            for delta in (-1, 1):
                with self.subTest(key=key, delta=delta):
                    self.assertIs(matched(market, dict(pair, **{key:pair[key] + delta})), False)

    def test_no_inferred_amount_or_request(self):
        market, pair = links()
        for key, fallback in (("buy_minimum", "expected"), ("sale_input", "approximate_lot"),
                              ("principal", "nominal_input"), ("requested_bps", "maximum_bps")):
            changed = pair.copy()
            changed[fallback] = changed.pop(key)
            self.assertIs(matched(market, changed), False)

    def test_all_receipts_must_be_distinct(self):
        market, pair = links()
        for a, b in combinations(("snapshot_ref", "buy_ref", "sale_ref", "pair_ref"), 2):
            with self.subTest(a=a, b=b):
                self.assertIs(matched(market, dict(pair, **{b:pair[a]})), False)

    def test_canonical_receipt_fingerprints(self):
        market, pair = links()
        for key in ("snapshot_ref", "buy_ref", "sale_ref", "pair_ref"):
            for bad in ("0"*63, "f"*65, "z"*64, pair[key].upper(), pair[key]+"\n", 0, None, [], {}):
                with self.subTest(key=key, bad=bad):
                    self.assertIs(matched(market, dict(pair, **{key:bad})), False)

    def test_unsupported_documents(self):
        market, pair = links()
        for bad in (None, [], {}, True, 1, "invalid"):
            self.assertIs(matched(market, bad), False)
            self.assertIs(matched(bad, pair), False)


if __name__ == "__main__":
    unittest.main()
