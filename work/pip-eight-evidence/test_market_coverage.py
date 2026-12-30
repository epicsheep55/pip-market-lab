from unittest import TestCase
from decimal import Decimal as D
import market_coverage as c


def sample(i,**change):
    return dict(dict(cycle=i,tag='a',pool='p',venue='ray',side='direct',target=620000,
                     ten=False,approved=False,migration=False,prior=False),**change)


class Coverage(TestCase):
    def test_unique_slots(self):
        rows=[sample(1),sample(2),sample(2,tag='b',prior=True),sample(3),sample(3,tag='b')]
        x=c.measure(rows)
        self.assertEqual((x['reviews'],x['cycles'],x['warned_cycles'],x['extra_cycles'],x['repeats']),(5,3,1,1,3))

    def test_time_and_identity(self):
        rows=[sample(1),sample(11),sample(12,pool='other'),sample(21,pool='other')]
        self.assertEqual(c.measure(rows)['extra_cycles'],1)

    def test_categories(self):
        q=c.measure([sample(1),sample(2,venue='pump',migration=True),sample(3,venue='pump',side='bridge',
                    ten=True,approved=True),sample(4,venue='pump',side='bridge',target=820000),
                    sample(5,venue='other'),sample(6,venue='pump',side='bridge',target=420000)])
        self.assertEqual((q['direct'],q['supported_direct'],q['direct_migration']),(3,1,1))
        self.assertEqual((q['other_venue'],q['small'],q['remaining']),(2,2,2))
        self.assertEqual((q['small_tens'],q['small_approved'],q['remaining_approved']),(1,1,0))

    def test_inconsistency(self):
        self.assertEqual(c.measure([sample(1,migration=True)])['other_passed'],1)
        for rows in ([sample(1),sample(1)],[sample(2),sample(1)],[sample(5,side='x')]):
            with self.assertRaises(ValueError):c.measure(rows)

    def test_favorable_cost(self):
        self.assertLess(c.favorable(),0)
        best=D(str(c.favorable()))
        for price in (D(60),D('61.29'),D(80)):
            for u in (D('.995'),D(1),D('1.005')):
                for p in (D('.42'),D('.62')):
                    units=(p/u+D('.000001'))
                    # Free purchase and an ideal mark. No full fee assumption needed.
                    net=units*min(u,1)*D('.97')-D('.00005')*price
                    debit=units*max(u,1)+D('.00150895')*price
                    self.assertLess(net-D('.85')*debit,best)

    def test_empty(self):
        self.assertEqual(sum(c.measure([]).values()),0)
