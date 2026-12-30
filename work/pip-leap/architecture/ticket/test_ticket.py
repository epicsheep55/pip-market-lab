from boundary import *
from screen import tally,run_case,verify_row,v
from types import SimpleNamespace
from decimal import Decimal
import unittest

def sample():
    c=SimpleNamespace(mint='x',pair='p',quote_pool='p',quote_mint_in_scope='x',quote_status='verified',
      quote_full=True,quote_at=99,exit_quote_at=99.5,entry_quote_raw=500000,tokens_quote_raw=520000,
      return_quote_raw=492000,quote_usdc_price=None,impact_pct=.2)
    return SimpleNamespace(coin=c,at=100)
class Test(unittest.TestCase):
    def test_round(self):
        self.assertEqual([fee(p)for p in MARKS],[2000,3000,3100,4000,5000,7500,10000])
        self.assertEqual(fee('60.0001'),3100)
    def test_threshold(self):
        self.assertTrue(gate(500000,481200,3100))
        self.assertFalse(gate(500000,481199,3100))
        self.assertEqual(fee_cap(500000,481199),F(6199,2))
        for r in ('0.995','1','1.005'):
            for v in range(300000,840000,2101):
                d,c=money(750000,v,r)
                cap=fee_cap(d,c)
                for fee1 in [5,300,5050,22000]:
                    self.assertEqual(gate(d,c,fee1),fee1<=cap)
    def test_sizing(self):
        self.assertEqual(size(False,True,True,True),420000)
        self.assertEqual(size(True,True,True,False),620000)
        self.assertEqual(size(True,True,True,True),820000)
        with self.assertRaises(ValueError):size(True,False,True,True)
    def test_other_deposit(self):
        self.assertTrue(fits(620000,'80',1521825))
        self.assertFalse(fits(620000,'150',1521825))
        self.assertFalse(fits(820000,'40',0))
    def test_size_prevents_reuse(self):
        r=run_case(sample(),.5,420000,20000)
        self.assertTrue(r['grid']['61.29']['test'])
        self.assertFalse(r['same'])
        self.assertEqual(r['grid']['61.29']['eligible'],[])
        self.assertEqual(estimate(620000,612000,None,20000,620000)['grid']['61.29']['eligible'],list(DEPOSITS))
        self.assertEqual(estimate(820000,800000,None,20000,820000)['grid']['61.29']['eligible'],[])
    def test_no_impact_relaxation(self):
        row=sample()
        m=(100,.5,'Network estimate $0.0200 per leg before rent. No executable wallet quote.')
        self.assertEqual(verify_row(row,.5,20000,m,v.IMMEDIATE),'checked')
        self.assertEqual(verify_row(row,.5,30000,m,v.IMMEDIATE),'no confirmation')
        row.coin.impact_pct=1.01
        self.assertEqual(verify_row(row,.5,20000,m,v.IMMEDIATE),'risk mismatch')
        row.coin.impact_pct=.7
        row.coin.quote_at=1
        self.assertEqual(verify_row(row,.5,20000,m,v.IMMEDIATE),'risk mismatch')
    def test_empty(self):
        self.assertEqual(tally([])['n'],0)
        g=tally([('cost',620000,None,20000,'absent',None)])
        self.assertEqual(g['flags']['unverified'],1)
        self.assertEqual(g['cases']['61.29'],{})
    def test_static(self):
        self.assertTrue(estimate(750000,749999,None,20000,620000)['fee_alone'])
        with self.assertRaises(ValueError):estimate(900000,900000,None,20000,620000)
        with self.assertRaises(ValueError):money(500000,500000,.970)
if __name__=='__main__':unittest.main()
