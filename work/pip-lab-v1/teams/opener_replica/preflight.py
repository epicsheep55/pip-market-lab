"""Original PIP-64 boundary suite plus checks specific to the opening projection."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from replica import (START,STOP,Counter,choices,join,grade,previous,seal,prices,SOL,
                     input_receipt,ORIG)
import unittest
import importlib.util
from types import SimpleNamespace


spec = importlib.util.spec_from_file_location('frozen_synthetic',ORIG/'synthetic.py')
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)


def trade(sec,slot,failed=False):
    t = old.event(0,slot=slot)
    t.ts = START+sec
    t.seq = 0
    t.failed = failed
    t.pool_quote_mint = SOL
    if failed:
        t.pool = t.migration_pool = None
    return t


def detail(slot,venue='pumpswap'):
    return SimpleNamespace(slot=slot,idx=1,seq=0,venue=venue)


def tape():
    return [trade(-1,1),trade(0,2),trade(1,3,True),trade(2699,4),trade(2700,5)]


def details():
    return [detail(s) for s in (1,2,4,5)]


class Opening(unittest.TestCase):
    def test_clean_join(self):
        c=Counter()
        rows=list(join(tape(),details(),c))
        self.assertEqual((c['before'],c['after'],c['attempts'],c['matches']),(1,1,3,2))
        self.assertEqual([t.ts for t,d in rows],[START,START+1,STOP-1])
        self.assertIsNone(rows[1][1])

    def test_missing_detail(self):
        with self.assertRaises(ValueError):
            list(join(tape(),[detail(1),detail(2),detail(5)],Counter()))

    def test_misclassified_failed_leg(self):
        with self.assertRaises(ValueError):
            list(join(tape(),[detail(i) for i in range(1,6)],Counter()))

    def test_wrong_venue(self):
        with self.assertRaises(ValueError):
            list(join(tape(),[detail(1),detail(2,'curve'),detail(4),detail(5)],Counter()))

    def test_duplicate_rows(self):
        with self.assertRaises(ValueError):
            list(join(tape(),[detail(k) for k in (1,2,2,4,5)],Counter()))
        with self.assertRaises(ValueError):
            list(join([*tape()[:2],*tape()[1:]],details(),Counter()))

    def test_margin_checks(self):
        for t,d in [(tape()[1:],details()),(tape()[:-1],details()),(tape(),details()[:-1]),
                    (tape(),details()[1:])]:
            with self.assertRaises(ValueError):
                list(join(t,d,Counter()))

    def test_new_clock_only(self):
        second = old.pairs()[1][1]
        events = [(trade(299,2),old.detail()),(trade(305,3),second),
                  (trade(1204,4),old.detail()),(trade(1205,5),second)]
        before = previous.BASE
        rows,top,n = choices(events)
        self.assertEqual((len(rows),top.slots,n,top.buy.reason,top.sell.reason),(1,1,4,'usable','usable'))
        self.assertEqual(previous.BASE,before)

    def test_exclusive_end(self):
        _,top,_ = choices([(trade(1,2),old.detail()),(trade(365,3),old.detail()),
                         (trade(1265,4),old.detail())])
        self.assertEqual((top.buy.reason,top.sell.reason),('no_reference','no_reference'))

    def test_unknown_instruction_withheld(self):
        row = old.detail(instruction='different')
        self.assertEqual(grade(trade(1,2),row),'unknown')
        _,top,_=choices([(trade(1,2),row),(trade(305,3),old.pairs()[1][1])])
        self.assertEqual(top.buy.reason,'prior_unknown')

    def test_precursor_minutes(self):
        marks = prices()
        self.assertEqual(marks['buy']['end_us'],(START+300)*1000000-1)
        self.assertEqual(marks['sell']['end_us'],(START+1200)*1000000-1)

    def test_projection_bytes(self):
        self.assertEqual(input_receipt(),dict(ranges=61,size=52885718))


if __name__=='__main__':
    tests=[t for cls in (old.Synthetic,Opening) for t in unittest.defaultTestLoader.loadTestsFromTestCase(cls)]
    names = [t.id().split('.')[-1] for t in tests]
    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(tests))
    if not result.wasSuccessful():
        raise SystemExit(1)
    print(seal(names))
