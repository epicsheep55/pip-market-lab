"""Deterministic fixtures without the archive."""
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from engine import (CALENDAR, COST, FIELDS, HEADERS, PAY, RECENT, START, decline, eras, extract,
                    omission, reinvest, spend)

def sample(value='0'):
    return [HEADERS['VW'],','.join(FIELDS),'192701,'+','.join(['0']*9+[value]),
            '192702,'+','.join(['0']*10),'']

def grab(lines):
    return extract(lines,'VW',CALENDAR[:2])

class Checks(unittest.TestCase):
    def test_dates(self):
        self.assertEqual((len(CALENDAR),RECENT,CALENDAR[RECENT+125]),(1198,1068,'2026-06'))
        self.assertEqual(len(dict(eras(126))['disjoint']),9)
        self.assertEqual(sum(len(v) for key,v in eras(126) if key!='disjoint'),1198-125*4)
    def test_convert(self):
        self.assertEqual(grab(sample('7.25'))[0][-1],.0725)
    def test_missing_prices(self):
        for value in ('-99.99','-999','','NaN','inf','-100','-101'):
            with self.subTest(value=value),self.assertRaises(ValueError):
                grab(sample(value))
    def test_calendar_invalidation(self):
        data=sample()
        for lines in (data[:-2],data[:2]+[data[2]]+data[2:],data[:2]+data[2:4][::-1],data[1:]):
            with self.assertRaises(ValueError):
                grab(lines)
    def test_fees(self):
        path,gains=reinvest([[0]*10]*3,'top','base')
        self.assertAlmostEqual(path[-1],40000/1.002*.999**3*.998,places=8)
        self.assertEqual(gains,[0]*3)
    def test_tracks(self):
        rows=[[0]*9+[1.0]]*2
        expectations={'top':160000,'blend':48400,'drift':52000}
        for key,goal in expectations.items():
            path,_=reinvest(rows,key,'free')
            self.assertAlmostEqual(path[-1],goal,places=8)
    def test_floor(self):
        high=spend([44000,33000],1,length=1)
        low=spend([43999,50000],1,length=1)
        self.assertEqual((high['paid'],high['above_floor'],low['paid']),(1,False,0))
        self.assertAlmostEqual(high['end'],30000)
        self.assertAlmostEqual(high['profit'],-10000)
    def test_resume(self):
        case=spend([40000,50000,55000],1,length=2)
        self.assertEqual((case['paid'],case['first_miss'],case['initial_streak']),(1,1,0))
        self.assertAlmostEqual(case['end'],50600)
        self.assertAlmostEqual(case['profit'],14600)
    def test_stress_savings(self):
        for levels,want in [([1,.5,-.7,.1],1/3.3),([-1,-.1],1)]:
            self.assertAlmostEqual(omission(levels,3),want)
        # Once removing a saving-month doubles the haircut, a former payout can vanish.
        self.assertEqual(spend([80000,88000],1,.5,1)['paid'],0)
    def test_draw(self):
        self.assertEqual(decline([10000.,80000.,30000.]),(.75,0,1))
        self.assertEqual(decline([50000.,60000.]),(0,0,0))

if __name__=='__main__':
    unittest.main()
