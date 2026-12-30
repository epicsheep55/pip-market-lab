"""Synthetic receipt-link tests. Run with Python 3.12 -B -I -S test_cost_link.py."""
from copy import deepcopy
from itertools import permutations, product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cost_link import linked


class CostLinks(unittest.TestCase):
    def setUp(self):
        self.pair = dict(pair_ref="a"*64, principal=500000, buy_minimum=7,
                         sale_minimum=490001, profile="screen74", at_ms=1000)
        self.cost = dict(self.pair, cost_ref="b"*64, review_ref="c"*64,
                         validated_ms=1010, expires_ms=1030,
                         coverage=["entry_fees", "network", "setup", "rent", "exit_fees", "net_sale"],
                         cap_met=True, recovery_met=True, counted_once=True, expected_refund_credited=False)
        self.at = 1020

    def test_read_only_result(self):
        before = deepcopy((self.pair, self.cost))
        self.assertIs(linked(self.pair, self.cost, self.at), True)
        self.assertEqual((self.pair, self.cost), before)

    def test_every_missing_field_fails(self):
        for source in (self.pair, self.cost):
            for key in list(source):
                saved = source.pop(key)
                self.assertIs(linked(self.pair, self.cost, self.at), False, key)
                source[key] = saved

    def test_all_binding_mismatches(self):
        changes = dict(pair_ref="d"*64, principal=500001, buy_minimum=8, sale_minimum=490000,
                       profile="screen75", at_ms=1001)
        for key, value in changes.items():
            self.assertIs(linked(self.pair, dict(self.cost, **{key:value}), self.at), False, key)
            self.assertIs(linked(dict(self.pair, **{key:value}), self.cost, self.at), False, key)

    def test_matching_invalid_values(self):
        for key, wrong in dict(principal=(500000.0, 0, 400000, 750000), profile=("other", "", None),
                               buy_minimum=(0, -1, True, 7.0), sale_minimum=(0, -1, True, 490001.0),
                               at_ms=(-1, True, 1000.0)).items():
            for value in wrong:
                self.assertIs(linked(dict(self.pair, **{key:value}), dict(self.cost, **{key:value}), self.at),
                              False, (key, value))

    def test_digest_format_and_role_separation(self):
        for key in ("pair_ref", "cost_ref", "review_ref"):
            for value in (None, "", [], 0, "B"*64, "g"*64, "0"*63, "0"*65, "a"*64+"\n"):
                pair = dict(self.pair, pair_ref=value) if key == "pair_ref" else self.pair
                self.assertIs(linked(pair, dict(self.cost, **{key:value}), self.at), False)
        for left, right in permutations(("pair_ref", "cost_ref", "review_ref"), 2):
            v = self.cost[right]
            pair = dict(self.pair, pair_ref=v) if left == "pair_ref" else self.pair
            self.assertIs(linked(pair, dict(self.cost, **{left:v}), self.at), False)

    def test_review_window(self):
        for when, expected in ((1009, False), (1010, True), (1029, True), (1030, False), (1031, False)):
            self.assertIs(linked(self.pair, self.cost, when), expected)
        self.assertIs(linked(self.pair, dict(self.cost, validated_ms=1000), 1000), True)
        self.assertIs(linked(self.pair, dict(self.cost, validated_ms=999), self.at), False)
        self.assertIs(linked(self.pair, dict(self.cost, expires_ms=1010), 1010), False)

    def test_millisecond_types(self):
        for value in (None, True, False, "1020", 1020.0, [], {}):
            self.assertIs(linked(self.pair, self.cost, value), False)
            for key in ("validated_ms", "expires_ms"):
                self.assertIs(linked(self.pair, dict(self.cost, **{key:value}), self.at), False)

    def test_all_coverage_orders(self):
        for order in permutations(self.cost["coverage"]):
            self.assertIs(linked(self.pair, dict(self.cost, coverage=list(order)), self.at), True)

    def test_coverage_exactly_once(self):
        items = self.cost["coverage"]
        for item in items:
            partial = [v for v in items if v != item]
            for altered in (partial, items+[item], partial+["unknown"], partial+[[]], partial+[partial[0]]):
                self.assertIs(linked(self.pair, dict(self.cost, coverage=altered), self.at), False)
        for altered in (None, tuple(items), set(items), "all"):
            self.assertIs(linked(self.pair, dict(self.cost, coverage=altered), self.at), False)

    def test_all_cost_decisions(self):
        keys = ("cap_met", "recovery_met", "counted_once", "expected_refund_credited")
        for values in product((False, True), repeat=4):
            cost = dict(self.cost, **dict(zip(keys, values, strict=True)))
            self.assertIs(linked(self.pair, cost, self.at), values == (True, True, True, False))
        for key in keys:
            for value in (None, 0, 1, "true", "false", []):
                self.assertIs(linked(self.pair, dict(self.cost, **{key:value}), self.at), False)

    def test_wrong_shape_or_extra_claim(self):
        for bad in (None, False, [], 0, "approved"):
            self.assertIs(linked(bad, self.cost, self.at), False)
            self.assertIs(linked(self.pair, bad, self.at), False)
        self.assertIs(linked(self.pair, dict(self.cost, extra_fee=1), self.at), False)


if __name__ == "__main__":
    unittest.main()
