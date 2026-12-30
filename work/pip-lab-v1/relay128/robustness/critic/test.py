"""Read-only PIP-439 challenges. Run under Python 3.12 -B -I -S."""
import csv
from bisect import bisect_left
from fractions import Fraction
from itertools import accumulate, product
from pathlib import Path
from runpy import run_path
import unittest

M = run_path(str(Path(__file__).with_name("module.py")))
sweep = M["strongest"]


def enumerate_starts(hours, exits):
    x = [t for t, _ in exits]
    prefix = list(accumulate((n for _, n in exits), initial=0))
    results = []
    for t in range(hours - 168 + 1):
        lo, hi = bisect_left(x, t), bisect_left(x, t+168)
        results.append((prefix[hi]-prefix[lo], hi-lo))
    best = max(n for n,_ in results)
    ties = [t for t, (n,_) in enumerate(results) if n == best]
    return ties[0], best, results[ties[0]][1], len(ties)


class Boundaries(unittest.TestCase):
    def test_first_last_and_half_open(self):
        self.assertEqual(sweep(169, [(0,3), (167,2), (168,1)]), (0,5,2,1))
        self.assertEqual(sweep(169, [(0,1), (167,2), (168,3)]), (1,5,2,1))
        self.assertEqual(sweep(168, [(0,5), (167,-3)]), (0,2,2,1))

    def test_disjoint_ties_keep_first_count(self):
        self.assertEqual(sweep(337, [(0,5), (1,0), (336,5)]), (0,5,2,2))
        self.assertEqual(sweep(169, [(0,-3), (168,-3)]), (0,-3,1,2))
        self.assertEqual(sweep(190, []), (0,0,0,23))

    def test_bad_coverage(self):
        for n, rows in [(167, []), (168, [(-1, 9)]), (169, [(169, 9)])]:
            with self.assertRaises(ValueError):
                sweep(n, rows)

    def test_exhaustive_signs(self):
        for values in product((-1, 0, 1), repeat=6):
            exits = list(zip((0, 1, 166, 167, 168, 172), values))
            self.assertEqual(sweep(173, exits), enumerate_starts(173, exits))


class Archive(unittest.TestCase):
    def test_reject_fee_and_cash_changes(self):
        folder = M["IDEAS"] / "round61"
        with (folder / "Accounts.csv").open(newline="") as src:
            account = next(csv.DictReader(src))
        with (folder / "Sales.csv").open(newline="") as src:
            first = next(csv.DictReader(src))
        with self.assertRaisesRegex(ValueError, "fee"):
            M["settlement"](first, "200")
        with self.assertRaisesRegex(ValueError, "settled cash"):
            M["check_history"](("48","full","kucoin","0"), [{**first,"settled":"8"}], account, {})

    def test_all_archive_starts(self):
        cases = M["analyze"]()
        self.assertEqual(len(cases), 24)
        starts, sales = 0, 0
        for hold, (folder, _) in M["SOURCES"].items():
            with (M["IDEAS"] / folder / "Sales.csv").open(newline="") as src:
                rows = list(csv.DictReader(src))
            for window, feed, micro in M["KEYS"]:
                base = M["START"][window]
                span = (M["END"]-base)//M["HOUR"]
                exits = [((M["utc"](r["exit"])-base)//M["HOUR"], M["scaled"](r["net"]))
                         for r in rows if (r["window"], r["feed"], r["micro"]) == (window, feed, micro)]
                t, net, count, ties = enumerate_starts(span, exits)
                case = cases[hold,window,feed,micro]
                self.assertEqual(M["utc"](case["start"]), base+t*M["HOUR"])
                self.assertEqual(M["utc"](case["end"]), base+(t+168)*M["HOUR"])
                self.assertEqual((M["scaled"](case["net"]),case["count"],case["ties"]), (net,count,ties))
                unremoved = sum(n for x,n in exits if net <= 0 or x < t or x >= t+168)
                self.assertEqual(Fraction(case["remaining"]), 8+Fraction(unremoved,10**12))
                starts += span-167
                sales += len(exits)
        self.assertEqual((starts,sales), (171384,1624))


if __name__ == "__main__":
    unittest.main()
