"""Synthetic only. Run with Python 3.12 -B -I -S test_selection.py."""
from itertools import product
from pathlib import Path
from runpy import run_path
import unittest

select = run_path(str(Path(__file__).with_name("selection.py")))["select"]


class Selection(unittest.TestCase):
    def test_zero_is_an_eligible_index(self):
        result = select([True, False, True], [True, True, True])
        self.assertEqual(result, dict(first=0, accepted_index=0, matching=[0, 2],
                                      rejected=1, expired=False))
        self.assertIs(type(result["accepted_index"]), int)

    def test_expired_first_cannot_be_replaced(self):
        self.assertEqual(select([False, True, True], [True, False, True]),
                         dict(first=1, accepted_index=None, matching=[1, 2],
                              rejected=1, expired=True))

    def test_disjoint_filters_preserve_scan_results(self):
        self.assertEqual(select([True, False, True], [False, True, False]),
                         dict(first=0, accepted_index=None, matching=[0, 2],
                              rejected=1, expired=True))

    def test_no_match_never_expires(self):
        for n in (0, 4):
            self.assertEqual(select([False]*n, [True]*n),
                             dict(first=None, accepted_index=None, matching=[],
                                  rejected=n, expired=False))

    def test_numeric_source_order_and_no_input_changes(self):
        scans = [i in (2, 7, 10, 11) for i in range(13)]
        review = [True]*13
        original = scans[:], review[:]
        result = select(scans, review)
        self.assertEqual(result["matching"], [2, 7, 10, 11])
        self.assertEqual(result["accepted_index"], 2)
        self.assertEqual(result["rejected"], 9)
        self.assertEqual((scans,review),original)

    def test_reject_malformed_lists_and_flags_anywhere(self):
        for a, b in (([True], []), (None, []), ((), []), ("", []),
                     ([True, 1], [True, False]), ([False, 0], [True, False]),
                     ([True, None], [False, True]), (["true"], [True]),
                     ([False, []], [False, False]), ([True, 1.0], [True, False])):
            for left, right in ((a, b), (b, a)):
                with self.subTest(left=left,right=right), self.assertRaises(ValueError):
                    select(left, right)

    def test_all_pairs_through_five_rows(self):
        for n in range(6):
            for flags in product((False, True), repeat=2*n):
                scans, review = list(flags[:n]), list(flags[n:])
                hit = scans.index(True) if True in scans else None
                chosen = hit if hit is not None and review[hit] else None
                result = select(scans, review)
                self.assertEqual(result, dict(first=hit, accepted_index=chosen,
                        matching=list(filter(scans.__getitem__, range(n))),
                        rejected=scans.count(False), expired=hit != chosen))
                self.assertIs(type(result["expired"]), bool)


if __name__ == "__main__":
    unittest.main()
