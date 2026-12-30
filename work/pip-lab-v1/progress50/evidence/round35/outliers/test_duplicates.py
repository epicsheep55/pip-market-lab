"""Invented identity labels only. No approvals or market data."""
from copy import deepcopy
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path
from runpy import run_path
import unittest

unique = run_path(str(Path(__file__).with_name("duplicates.py")))["unique"]
SOURCES = (("market", "snapshot_ref"), ("pair", "pair_ref"), ("pair", "buy_ref"),
           ("pair", "sale_ref"), ("cost", "cost_ref"), ("cost", "review_ref"))


def sample(n):
    def label(key):
        return sha256(f"synthetic-{n}-{key}".encode()).hexdigest()
    clock = 1000+n
    link = dict(snapshot_ref=label("snapshot"), i=0, cycle=n+1, asset=1, pool=2, at_ms=clock)
    pair = dict(link, pair_ref=label("pair"), buy_ref=label("buy"),
                sale_ref=label("sale"), buy_ms=clock+5)
    return dict(market=dict(link, first=0), pair=pair, review_ms=clock+20,
                cost=dict(pair_ref=pair["pair_ref"], cost_ref=label("cost"),
                          review_ref=label("review")))


def change(block, key, value):
    block["market"][key] = block["pair"][key] = value


def replace_source(block, role, value):
    part, key = role
    block[part][key] = value
    if key == "snapshot_ref":
        block["pair"][key] = value
    if key == "pair_ref":
        block["cost"][key] = value


class Duplicates(unittest.TestCase):
    def test_empty_and_partial_series_remain_unmodified(self):
        self.assertIs(unique([]), True)
        blocks = [sample(i) for i in range(3)]
        blocks[0].update(pair=None, cost=None)
        blocks[1]["cost"] = None
        saved = deepcopy(blocks)
        self.assertIs(unique(blocks), True)
        self.assertEqual(saved, blocks)

    def test_new_scan_same_market_review_overlap_and_nonzero_first(self):
        a, b = sample(0), sample(1)
        b["review_ms"] = a["review_ms"]-1
        change(b, "i", 7)
        b["market"]["first"] = 7
        self.assertIs(unique([a,b]), True)

    def test_tied_clocks_on_distinct_assets(self):
        a, b = sample(0), sample(1)
        for key, value in (("asset", 3), ("pool", 4), ("at_ms", 1000), ("cycle", 1)):
            change(b,key,value)
        self.assertIs(unique([a,b]), True)

    def test_duplicate_dated_identity_even_with_reissued_references(self):
        for key in ("cycle", "at_ms"):
            with self.subTest(key=key):
                a,b = sample(0),sample(1)
                change(b,key,a["market"][key])
                change(b,"pool",3)
                self.assertIs(unique([a,b]), False)
        self.assertIs(unique([sample(0),sample(0)]), False)

    def test_no_reordering_or_later_first(self):
        self.assertIs(unique([sample(2),sample(1)]), False)
        later = sample(0)
        change(later,"i",1)
        self.assertIs(unique([later]), False)

    def test_pair_link_requires_every_original_field(self):
        for key in ("snapshot_ref", "i", "cycle", "asset", "pool", "at_ms"):
            with self.subTest(key=key):
                b = sample(0)
                b["pair"][key] = "0"*64 if key=="snapshot_ref" else b["pair"][key]+1
                self.assertIs(unique([b]), False)
        b = sample(0)
        b["pair"]["i"] = False
        self.assertIs(unique([b]), False)

    def test_cannot_splice_different_snapshots(self):
        for key in ("pair","cost"):
            b = sample(0)
            b[key] = sample(1)[key]
            self.assertIs(unique([b]), False)
        left, right = sample(0),sample(1)
        left.update(cost=None)
        right.update(pair=None)
        self.assertIs(unique([left,right]), False)

    def test_reuse_between_distinct_roles_of_one_block(self):
        for (part,key), destination in combinations(SOURCES,2):
            with self.subTest(key=key,destination=destination):
                b = sample(0)
                replace_source(b,destination,b[part][key])
                self.assertIs(unique([b]), False)

    def test_reuse_across_any_two_attempts_or_roles(self):
        for (part,key), destination in product(SOURCES,repeat=2):
            with self.subTest(key=key,destination=destination):
                a,b = sample(0),sample(2)
                replace_source(b,destination,a[part][key])
                self.assertIs(unique([a,sample(1),b]), False)

    def test_malformed_inputs_return_false(self):
        for invalid in (None, (), {}, [None], [{}], [dict(sample(0),market=None)],
                        [dict(sample(0),pair=[])], [dict(sample(0),cost=True)]):
            self.assertIs(unique(invalid), False)
        for part in (None,"market","pair","cost"):
            for field in (sample(0)[part] if part else sample(0)):
                b = sample(0)
                del (b[part] if part else b)[field]
                self.assertIs(unique([b]), False)

    def test_reject_malformed_sources(self):
        for role, wrong in product(SOURCES,(None,True,[],"","f"*63,"A"*64,"g"*64)):
            b = sample(0)
            replace_source(b,role,wrong)
            self.assertIs(unique([b]), False)

    def test_exact_integer_times_and_indices(self):
        for value in (False, True, -1, 0, 1.0, None):
            for part, key in ((None,"review_ms"),("pair","buy_ms"),("market","at_ms")):
                b = sample(0)
                (b[part] if part else b)[key] = value
                self.assertIs(unique([b]), False)
        for value in (False,True,-1,0.0,None):
            b = sample(0)
            change(b,"i",value)
            b["market"]["first"] = value
            self.assertIs(unique([b]), False)


if __name__ == "__main__":
    unittest.main()
