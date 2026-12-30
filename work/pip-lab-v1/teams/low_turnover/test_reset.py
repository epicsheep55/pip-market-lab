"""Tiny synthetic examples with intentionally missing and adverse prices."""
import unittest
from score import COSTS, START, above, concentration, proceeds, replay, ticket


class Tiny:
    symbols = ['A','B','C','D','E']
    n = 600

    def __init__(self):
        self.reviews = {i:(set(range(5)), set(), (0,1), (0,)) for i in range(168,self.n,6)}
        self.prices = {}

    def mark(self, t):
        return t*3600

    def price(self, j, i, field=0):
        return self.prices.get((j,i,field),100.)

    def run(self, right=402):
        return replay(self,168,right,'reset',COSTS['standard'])


class Examples(unittest.TestCase):
    def test_blocked_no_replacement(self):
        x = Tiny()
        r, rows, _ = x.run()
        self.assertEqual((r['sales'],rows[0]['symbol'],rows[0]['exit']), (1,'A',265*3600))
        self.assertGreater(r['blocked'],0)

    def test_own_reset_without_quorum(self):
        x = Tiny()
        x.reviews[270] = ({0}, {0}, (), ())
        r, rows, _ = x.run()
        self.assertEqual((r['no_quorum'], r['releases'],rows[1]['entry']), (1,1,277*3600))

    def test_sale_hour_not_a_reset(self):
        x = Tiny()
        x.prices[0,174,2] = 85
        x.reviews[174] = (set(range(5)), {0}, (1,), (1,))
        r, rows, _ = x.run()
        self.assertEqual((r['sales'],r['releases'],rows[0]['exit']),(1,0,174*3600))

    def test_reset_while_in_other_position(self):
        x = Tiny()
        x.prices[0,169,2] = 84
        x.reviews[174] = (set(range(5)),set(),(1,0),(1,))
        x.reviews[180] = (set(range(5)),{0},(1,),(1,))
        r, rows, _ = x.run()
        self.assertEqual([t['symbol'] for t in rows],['A','B','A'])
        self.assertEqual(r['releases'],1)

    def test_missing_entry_is_skipped(self):
        x = Tiny()
        x.prices[0,169,0] = 0
        r, rows, first = x.run()
        self.assertEqual((r['missed_entry'],len(rows),first[0]),(1,1,175))

    def test_missing_held_or_exit_hour_halts(self):
        for i in (179,265):
            x = Tiny()
            x.prices[0,i,0] = 0
            r, rows, _ = x.run()
            self.assertEqual((r['unpriced_at'],r['cash'],r['net'],r['closed_net'],len(rows)),
                             (i*3600, START-623100,None,0,0))

    def test_stop_worse_gap(self):
        x = Tiny()
        x.prices[0,172,0] = 70
        x.prices[0,172,2] = 65
        r, rows, _ = x.run()
        self.assertEqual((r['worse_gaps'],rows[0]['ratio']),(1,.70))

    def test_timer_sells_before_low(self):
        x = Tiny()
        x.prices[0,265,2] = 70
        self.assertEqual(x.run()[1][0]['reason'],'time')

    def test_calendar_cutoff(self):
        self.assertEqual(Tiny().run(264)[0]['sales'],0)
        self.assertEqual(Tiny().run(270)[0]['sales'],1)

    def test_costs_and_size(self):
        self.assertEqual(ticket(4261999,3100),0)
        self.assertEqual(ticket(4262000,3100),420000)
        self.assertEqual(ticket(8000000,3100),620000)
        self.assertEqual(proceeds(620000,1,COSTS['standard'])['net'],-8678)
        self.assertLess(proceeds(620000,1,COSTS['sale15'])['net'],-8678)

    def test_comparison_is_strict_and_keeps_unknown(self):
        self.assertIsNone(above(1,None))
        self.assertFalse(above(1,1))
        self.assertIsNone(concentration(None,{'A':2},'asset')['without_asset'])
        self.assertEqual(concentration(1,{'A':2,'B':-1},'asset')['without_asset'],-1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
