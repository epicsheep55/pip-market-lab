"""Offline invented examples. No data access or historical observations required."""
import math
from pathlib import Path
from random import Random
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from model import (BILL, PORTS, INIT, JAN, DATES, header, choices, parse_value, parse, initial, 
                   spend, ceiling, grow, exposure, lose_one)

class Tests(unittest.TestCase):
    def test_missing(self):
        for item in ['','-999','-99.99','nan','inf','-100']:
            self.assertIsNone(parse_value(item,False))
        self.assertIsNone(parse_value('0',True))
        self.assertEqual(parse_value('0',False),0)
        rows=[0]*len(DATES)
        rows[JAN[1998]]=None
        a,m=choices(rows,12)
        self.assertEqual(m['skipped'],1)
        self.assertNotIn(1998,a)
        self.assertEqual(m['truncated'],1)
        self.assertEqual(choices(rows,180)[1]['skipped'],15)
    def test_calendar(self):
        rows=['test',','.join(header())]+[t+(',0'*32) for t in DATES]
        self.assertEqual(len(parse(rows,'test')),len(DATES))
        rows[-1]=rows[-2]
        self.assertRaises(ValueError,parse,rows,'test')
        rows[1]=rows[1].replace('SMALL','BIG')
        self.assertRaises(ValueError,parse,rows,'test')
    def test_threshold(self):
        self.assertEqual(spend(43999,[2.0,1.0],0)['paid'],1)
        a=spend(44000,[.9],0)
        self.assertTrue(a['full'])
        self.assertEqual(a['end'],36000)
        self.assertFalse(a['floor'])
        self.assertEqual(a['profit'],-4000)
        self.assertEqual(spend(44000,[1],12,True)['paid'],0)
        self.assertEqual(spend(44000*1.03,[1],12,True)['paid'],1)
    def test_charge_and_drift(self):
        w=40000/1.002*.998
        self.assertAlmostEqual(initial('base'),w)
        path,dd=grow([0,.2,-.5],'base')
        self.assertAlmostEqual(path[0],w*.9995)
        self.assertAlmostEqual(dd,1-.5*.9995)
        block=[[1.]*16+[0.]*16]*2
        self.assertAlmostEqual(exposure(block,'drift')[1],2/3)
        self.assertEqual(exposure(block,'mix'),[.5,.5])
        for p,k in PORTS.items():
            self.assertEqual(exposure([list(range(32))],p),[sum(k)/len(k)])
    def test_best_year(self):
        year=[.1]+[0.]*11
        self.assertEqual(lose_one(year+year),[0.]*12+year)
        self.assertEqual(lose_one([-.1]*12),[-.1]*12)
        self.assertEqual(lose_one([.1,-.8]+[0.]*10+year),[.1,-.8]+[0.]*22)
    def test_spending_bound(self):
        self.assertAlmostEqual(ceiling(50000,[1.1])['capacity'],50000-50000/1.1)
        self.assertAlmostEqual(ceiling(50000,[1,1])['spend_capacity'],5000)
        self.assertTrue(ceiling(50000,[.5,3])['zero'])
        self.assertEqual(ceiling(50000,[.5,3])['capacity'],0)
        rng=Random(304)
        for _ in range(500):
            opening=rng.uniform(30000,800000)
            factors=[rng.uniform(.85,1.22) for __ in range(24)]
            result=ceiling(opening,factors)
            def feasible(amount,retain):
                balance=opening
                for f in factors:
                    balance-=amount
                    if balance<40000: return False
                    balance*=f
                    if balance<40000: return False
                return not retain or balance>=opening
            for key,keep in [('capacity',True),('spend_capacity',False)]:
                cap=result[key]
                self.assertFalse(feasible(cap+.001,keep))
                if cap>.001:
                    self.assertTrue(feasible(cap-.001,keep))
                self.assertEqual(feasible(0,keep),not result['zero' if keep else 'floor_impossible'])

if __name__=='__main__':
    unittest.main()
