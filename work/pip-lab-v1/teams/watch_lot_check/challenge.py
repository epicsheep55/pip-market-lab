"""Synthetic PIP-126 selection, time, quantity and arithmetic controls. Print counts only."""
from copy import deepcopy
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from random import Random
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check import totals

PIN = "48a6eb2d854b566bf0ba99dc8a26c9ea326aec37d2b41875429936bdcea748a4"
PRI = "tie absent backwards unpriced mistimed unknown_scale scale_conflict smaller larger exact".split()
TIERS = "at_floor at_middle at_cap at_other".split()
DETAILS = "same_input not_larger_input bounded positive exact_tier exact_fit exact_guard".split()
FIELDS = ["starts", "matched_tier", *TIERS, *PRI, *DETAILS]
EPS = F(1, 10**60)


def synthetic(offset=0, cycle=10, *, pool=1, guard=True, amount=620000, units=100, back=610000,
              scale=6, goal=620000, buy=None, sell=None, priced=True):
    t = F(100) + offset
    buy = t - 1 if buy is None else F(buy)
    sell = t if sell is None else F(sell)
    if not priced:
        amount = units = back = buy = sell = None
    return dict(t=t, cycle=cycle, pool=pool, guard=guard, amount=amount, units=units, back=back,
                scale=scale, goal=goal, buy=buy, sell=sell)


def checked(rows):
    answer = totals(rows)
    assert set(answer) == set(FIELDS)
    assert all(type(v) is int and v >= 0 for v in answer.values())
    assert sum(answer[x] for x in PRI) == sum(answer[x] for x in TIERS) == answer["starts"]
    matched = sum(answer[x] for x in ("smaller", "larger", "exact"))
    assert answer["same_input"] <= answer["not_larger_input"] <= matched
    assert answer["bounded"] <= answer["not_larger_input"]
    assert answer["bounded"] + answer["positive"] <= matched
    assert answer["exact_fit"] <= answer["exact_tier"] <= answer["matched_tier"] <= answer["starts"]
    assert all(answer[x] <= answer["exact"] for x in ("exact_fit", "exact_tier", "positive", "exact_guard"))
    return answer


def pair(a, b):
    return checked([b, a])


class Controls(unittest.TestCase):
    grid, hierarchy = 0, 0

    def test_no_start(self):
        self.assertEqual(checked([]), dict.fromkeys(FIELDS, 0))
        self.assertEqual(checked([synthetic(0, guard=False), synthetic(1, priced=False),
                                  synthetic(5300), synthetic(6800)]), dict.fromkeys(FIELDS, 0))
        self.assertEqual(checked([synthetic(5300-EPS)])["starts"], 1)

    def test_first_guarded_start(self):
        rows = [synthetic(-50, 1, guard=False), synthetic(-30, 2, priced=False),
                synthetic(amount=700000, goal=None), synthetic(30, 20, amount=420000), synthetic(900, 30)]
        x = checked(rows[::-1])
        self.assertEqual((x["at_other"], x["matched_tier"], x["starts"], x["exact"]), (1, 0, 1, 1))

    def test_start_tie(self):
        base = synthetic(0, 10, amount=820000, goal=820000)
        for tied in (synthetic(0, 11), synthetic(0, 8, guard=False), synthetic(0, 7, priced=False)):
            x = checked([synthetic(910, 15), tied, base])
            self.assertEqual((x["tie"], x["at_cap"], x["matched_tier"], x["starts"]), (1, 1, 1, 1))

    def test_no_replacement(self):
        a, recovery = synthetic(), synthetic(1100, 30, back=720000)
        for endpoint, name in [(synthetic(910, 20, priced=False), "unpriced"),
                               (synthetic(910, 10), "backwards"), (synthetic(910, 20, scale=None), "unknown_scale"),
                               (synthetic(910, 20, units=101), "larger"), (synthetic(910, 20, sell=999), "mistimed")]:
            x = checked([recovery, endpoint, a])
            self.assertEqual((x[name], x["positive"]), (1, 0))
        x = checked([a, synthetic(950, 8), synthetic(950, 9, guard=False, priced=False), recovery])
        self.assertEqual(x["tie"], 1)
        x = checked([a, synthetic(910, 20, guard=False), recovery, synthetic(1100, 31)])
        self.assertEqual((x["exact_guard"], x["exact"], x["positive"]), (0, 1, 0))

    def test_time_edges(self):
        a = synthetic()
        for delay, name in ((900-EPS, "absent"), (900, "exact"), (900+EPS, "exact"),
                            (1500-EPS, "exact"), (1500, "exact"), (1500+EPS, "absent")):
            self.assertEqual(pair(a, synthetic(delay, 11))[name], 1)
        for buy, sale, name in [(100, 1050, "mistimed"), (100+EPS, 1050, "exact"),
                                (950, 1000-EPS, "mistimed"), (950, 1000, "exact"),
                                (1590, 1600, "exact"), (1590, 1600+EPS, "mistimed")]:
            self.assertEqual(pair(a, synthetic(1500, 11, buy=buy, sell=sale))[name], 1)

    def test_priority_grid(self):
        n = 0
        for tied, backwards, missing, mistimed, absent_a, different, absent_b in product((False, True), repeat=7):
            a = synthetic(scale=None if absent_a else 6)
            b = synthetic(920, 9 if backwards else 11, priced=not missing, sell=999 if mistimed else 1020,
                          scale=None if absent_b else 7 if different else 6)
            rows = [b, a, synthetic(1100, 30, back=900000)]
            if tied:
                rows.append(synthetic(920, 14, priced=False))
            flags = [tied, backwards, missing, mistimed, absent_a or absent_b, different, True]
            names = ["tie", "backwards", "unpriced", "mistimed", "unknown_scale", "scale_conflict", "exact"]
            x = checked(rows)
            self.assertEqual(x[names[flags.index(True)]], 1)
            n += 1
        type(self).hierarchy = n
        self.assertEqual(n, 128)

    def test_exact_input_grid(self):
        n = 0
        classes = {420000: "at_floor", 620000: "at_middle", 820000: "at_cap", 750000: "at_other"}
        for amount, goal, later, units, guard, scale in product(classes, (None, 420000, 620000, 820000),
                                                              (420000, 620000, 820000, 750000),
                                                              (99, 100, 101), (False, True), (0, 6, 18)):
            for minimum in (amount-1, amount, amount+1, later-1, later, later+1):
                a = synthetic(amount=amount, goal=goal, scale=scale, back=1)
                b = synthetic(1200, 20, amount=later, units=units, guard=guard, back=minimum, scale=scale, goal=None)
                expected = dict.fromkeys(FIELDS, 0)
                expected["starts"] = expected[classes[amount]] = 1
                exact = units == 100
                expected[{99:"smaller", 100:"exact", 101:"larger"}[units]] = 1
                expected["matched_tier"] = int(amount == goal)
                expected["same_input"] = int(amount == later)
                expected["not_larger_input"] = int(later-amount <= 0)
                expected["bounded"] = int(max(minimum-later, later-amount) <= 0)
                expected["positive"] = int(exact and minimum-amount >= 1)
                expected["exact_guard"] = int(exact and guard)
                expected["exact_tier"] = int(exact and goal == amount)
                expected["exact_fit"] = int(exact and goal == amount and amount < 820000)
                self.assertEqual(pair(a, b), expected)
                n += 1
        type(self).grid = n
        self.assertEqual(n, 6912)

    def test_different_pool_and_permutations(self):
        rows = []
        for pool in range(4):
            rows.append(synthetic(pool=pool))
        rows.extend([synthetic(900, 40, pool=0, guard=False, back=620001),
                     synthetic(1000, 18, pool=2, priced=False), synthetic(1500, 20, pool=3, units=50)])
        expect = checked(rows)
        self.assertEqual([expect[k] for k in ("starts", "exact", "unpriced", "smaller", "absent")], [4, 1, 1, 1, 1])
        for seed in range(40):
            Random(seed).shuffle(rows)
            before = deepcopy(rows)
            self.assertEqual(checked(rows), expect)
            self.assertTrue(rows == before)

    def test_invalid_inputs(self):
        for key, bad in [("t", -EPS), ("t", F(7200)), ("t", 100.0), ("cycle", True), ("cycle", 0),
                         ("pool", False), ("guard", 1), ("amount", 0), ("back", True), ("units", None),
                         ("buy", None), ("sell", 1.0), ("scale", -1), ("scale", 19), ("scale", True),
                         ("goal", 500000), ("goal", 620000.0)]:
            self.assertRaises(ValueError, totals, [{**synthetic(), key: bad}])

    def test_arbitrary_precision(self):
        a = synthetic(amount=10**70, units=10**70+1)
        b = synthetic(1000, 20, amount=10**70+1, units=10**70+1, back=10**70+1)
        x = pair(a, b)
        self.assertEqual((x["exact"], x["same_input"], x["positive"], x["bounded"]), (1, 0, 1, 0))


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sha256((HERE/"check.py").read_bytes()).hexdigest() == PIN
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Controls))
    if not result.wasSuccessful():
        sys.exit(1)
    print(json.dumps(dict(method_sha256=PIN, challenge_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                          groups=result.testsRun, priority_combinations=Controls.hierarchy,
                          arithmetic_combinations=Controls.grid, permutations=40, synthetic_only=True,
                          python=sys.version.split()[0]), sort_keys=True, indent=2))
