"""Synthetic-only tests for the material change list."""
from itertools import product
from pathlib import Path
from runpy import run_path
import unittest

changes = run_path(str(Path(__file__).with_name("audit.py")))["changes"]
FLAGS = ("dex confirmed source same_mint same_pool covered migration rug macro "
         "veto quote route_also exit_skipped").split()
LABELS = "quote_reason macro_reason inferred base impact_kind band side".split()
EXCLUDED = "i at cycle asset pool principal fee amount back threshold ceiling".split()
AGES = ("fresh","stale","unknown")


def example():
    return {**dict.fromkeys(FLAGS,False),**dict.fromkeys(LABELS,"unknown"),
            **dict.fromkeys(EXCLUDED,1),"migration_at":None}


class Changes(unittest.TestCase):
    def test_each_material_field_in_both_directions(self):
        a = example()
        for k in FLAGS+LABELS+["migration_at"]:
            b = dict(a)
            b[k] = True if k in FLAGS else "changed" if k in LABELS else 100
            with self.subTest(key=k):
                self.assertEqual(changes(a,b,"unknown","unknown"),[k])
                self.assertEqual(changes(b,a,"fresh","fresh"),[k])

    def test_exclusions_alone_and_together(self):
        a = example()
        b = dict(a)
        for k in EXCLUDED:
            b[k] = 2
            with self.subTest(key=k):
                self.assertEqual(changes(a,b,"fresh","fresh"),[])

    def test_each_freshness_transition_including_unchanged(self):
        row = example()
        for old,new in product(AGES,repeat=2):
            with self.subTest(old=old,new=new):
                self.assertEqual(changes(row,row,old,new),[] if old==new else ["freshness"])

    def test_stamp_alone_and_with_age_change(self):
        a,b = dict(example(),migration_at=100.0),dict(example(),migration_at=100.001)
        self.assertEqual(changes(a,b,"fresh","fresh"),["migration_at"])
        self.assertEqual(changes(a,b,"stale","fresh"),["migration_at","freshness"])

    def test_order_and_immutability(self):
        a = example()
        b = {k:None for k in reversed(a)}
        b["migration_at"] = 12
        saved = (a.copy(),b.copy())
        names = FLAGS+LABELS+["migration_at","freshness"]
        self.assertEqual(changes(a,b,"unknown","stale"),names)
        self.assertEqual((a,b),saved)

    def test_false_is_not_integer_zero_and_null_is_not_absent(self):
        self.assertEqual(changes({"quote":False},{"quote":0},"fresh","fresh"),["quote"])
        self.assertEqual(changes({},{"side":None},"unknown","unknown"),["side"])


if __name__ == "__main__":
    unittest.main()
