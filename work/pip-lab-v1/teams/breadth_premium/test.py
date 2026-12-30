"""Synthetic PIP-249 checks, no market data."""
from datetime import date
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from source import S, Tape, ONE, attach_day
from ledger import USD,reason,signal,simulate,sell


def fixture():
    d = date(2024,2,5)
    tapes = {}
    for k,n in enumerate('ABCDEFG'):
        t = tapes[n] = Tape()
        for i in range(-30,7):
            day = d+i*ONE
            t.opening[day] = S
            t.close[day] = S if i!=-2 else S+k+1
            t.turnover[day] = (8-k)*10**6*S*S
    return d,tapes


class Synthetic(unittest.TestCase):
    def test_nested_six(self):
        d,t = fixture()
        p = signal(t,d)
        self.assertEqual(p['narrow'],list('FED'))
        self.assertEqual(p['wide'],list('GFE'))
        t['G'].close[d-ONE] = 0
        t['E'].turnover[d] = 0
        self.assertEqual(signal(t,d),p)

    def test_missing_day(self):
        d,t = fixture()
        del t['G'].turnover[d-30*ONE]
        self.assertEqual(signal(t,d)['wide'],list('FED'))
        del t['A'].turnover[d-8*ONE]
        self.assertEqual(signal(t,d)['narrow'],[])

    def test_no_positive(self):
        d,t = fixture()
        for n in 'ABCDEF':
            t[n].close[d-2*ONE] = S
        self.assertEqual(signal(t,d)['wide'],[])

    def test_gap_does_not_cancel_buy(self):
        t = Tape()
        day = date(2024,2,5)
        attach_day(t,day,{0:(7,9,5,10)},24)
        self.assertEqual(t.opening[day],7)
        self.assertFalse(t.close or t.turnover)

    def test_denial(self):
        d,t = fixture()
        self.assertEqual(reason(t['A'],d,'A',5*USD-1),'minimum')
        self.assertEqual(reason(t['A'],d,'A',80_000*USD),'')
        self.assertEqual(reason(t['A'],d,'A',80_000*USD+1),'volume')
        summary,trades,_,issues=simulate(t,'early',20,'pilot','wide',{d:signal(t,d)})
        self.assertEqual((summary['cash'],len(trades),len(issues)),(8*USD,0,3))

    def test_no_unknown_exit(self):
        d,t = fixture()
        del t['E'].close[d+6*ONE]
        summary,trades,months,issues=simulate(t,'early',20,'fixed','wide',{d:signal(t,d)})
        self.assertEqual((summary['cash'],trades,months,issues[0]['reason']),(None,[],[],'missing_close'))

    def test_no_synthetic_marks(self):
        d,t = fixture()
        del t['E'].close[d+ONE]
        summary,trades,*_=simulate(t,'early',20,'fixed','wide',{d:signal(t,d)})
        self.assertEqual((summary['dd_ppm'],len(trades),summary['missing_marks']),(None,3,1))

    def test_gross(self):
        self.assertEqual(sell(1_000_001,3,5,20),(1666668,1663334))
        d,t = fixture()
        summary,trades,*_=simulate(t,'early',20,'fixed','wide',{d:signal(t,d)})
        self.assertEqual((summary['net'],len(trades)),(-summary['costs'],3))

    def test_payout(self):
        d,t = fixture()
        for a in t.values():
            a.close[d+6*ONE] = 2*S
        summary,_,months,_=simulate(t,'early',20,'payout','wide',{d:signal(t,d)})
        self.assertEqual(months[0]['paid'],4_000*USD)
        self.assertLessEqual(abs(summary['cash']-40_000*USD),9_999)
        self.assertEqual(summary['cash']+summary['paid'],summary['net']+40_000*USD)


if __name__=='__main__':
    unittest.main()
