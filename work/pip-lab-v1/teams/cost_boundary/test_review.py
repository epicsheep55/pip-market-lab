"""Boundary fixtures for the independent ledger. Synthetic bars only in fixture tests."""
from pathlib import Path
import json
import unittest
import audit as a


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.origin=a.start('2025-02')
        self.opens=[10.]*672
        self.low=[10.]*672
        self.series={'demo':(self.opens,self.low,self.opens,[1.]*672)}

    def play(self,hours,delay=7):
        return a.replay(self.series,self.origin,self.origin,self.origin+672,
                        {self.origin+t:'demo' for t in hours},delay,a.COSTS[-1],0)

    def test_pending_occupied_and_missing_attempt_releases(self):
        self.opens[7]=0.
        ledger,diagnosis=self.play([0,6,12])
        self.assertEqual(ledger['audit'],{'signals':3,'taken':1,'time':1,'no_entry':1})
        self.assertEqual(diagnosis['skipped_pending'],1)
        self.assertEqual(ledger['rows'][0][2],(self.origin+19)*a.H)

    def test_missing_before_time_sale(self):
        self.opens[102]=0.
        ledger,_=self.play([0,6,12])
        self.assertIsNone(ledger['net'])
        self.assertEqual(ledger['missing']['gap'],(self.origin+102)*a.H)
        self.assertEqual(ledger['n'],0)

    def test_missing_at_time_sale(self):
        self.opens[103]=0.
        ledger,_=self.play([0])
        self.assertIsNone(ledger['net'])
        self.assertEqual(ledger['audit']['unpriced'],1)

    def test_signal_in_stop_hour_blocked(self):
        self.low[12]=8.5
        ledger,c=self.play([0,6,12,18])
        self.assertEqual(c['skipped_pending'],1)
        self.assertEqual(c['signals_on_exit'],1)
        self.assertEqual(ledger['audit']['taken'],2)
        self.assertEqual(ledger['rows'][0][6],-93000)
        self.assertEqual(ledger['n'],2)

    def test_gap_worse_than_stop(self):
        self.opens[8]=self.low[8]=7.
        ledger,_=self.play([0])
        self.assertEqual(ledger['rows'][0][6],-186000)

    def test_time_sale_uses_open_before_intrabar_low(self):
        self.low[103]=1.
        ledger,_=self.play([0])
        self.assertEqual(ledger['rows'][0][4],'time')
        self.assertEqual(ledger['net'],0)

    def test_last_hour_in_month_eligible(self):
        # 672 hours. Decision hour 568 + 7 + 96 = 671, the last allowed exit.
        ledger,c=self.play([568])
        self.assertEqual(ledger['n'],1)
        self.assertEqual(c['exits_last_hour'],1)
        self.assertEqual(self.play([569])[0]['audit']['late'],1)

    def test_cash_grid_margin_and_cap(self):
        cases=json.loads(a.load('economics/Cases.json',a.CASES))
        for h in cases['histories']:
            for c in h['cases']:
                self.assertIsNotNone(c['net'])
                self.assertNotEqual(c['net'],0)
                cash=8_000_000
                for sig,sym,entry,exit,why,stake,profit,balance,cost in c['rows']:
                    self.assertEqual((entry-sig)//3600,h['delay'])
                    self.assertEqual(cash+profit,balance)
                    self.assertLessEqual(stake+2*c['flat'],min(cash//10,820000))
                    self.assertTrue(420000<=stake<=620000 and stake%10000==0)
                    cash=balance
            if h['threshold']['status']=='positive':
                for i,r in enumerate(h['threshold']['check']):
                    self.assertTrue(r['unchanged'])
                    self.assertEqual(r['actual_net'],r['fixed_net'])
                    self.assertEqual(i==0,r['actual_net']>0)


if __name__=='__main__':
    unittest.main()
