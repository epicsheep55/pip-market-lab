"""Synthetic coverage checks. Each recorded YES comes from a vote, never a proxy."""
from verify import check,audit
from metrics import *
import unittest
def sample(tag='possible',no=(),size=620000,optional=2,market='a'):
    v=set(ROLES)-WALLET-set(no)
    b={k:True for k in ORDER}
    for k,r in [('rug','RUG_GUARD'),('migrated','MIGRATION'),('actual_macro','MACRO_CHIEF'),('liquidity','LIQUIDITY_WARDEN')]:
        b[k]=r in v
    pair=tag in ('possible','impact','cost','no_mark')
    b.update(two_plus=optional>=2,verified=pair and tag!='no_mark',impact=tag in ('possible','cost'),cost=tag=='possible')
    return dict(votes=v,bits=b,price=tag,pair=pair,desired=size,size=SIZES[size],identity=market,rate=None,optional=optional)
class Test(unittest.TestCase):
    def test_empty(self):self.assertEqual(check(tally([])),0)
    def test_clean(self):
        m=tally([sample()])
        self.assertEqual(check(m),1);self.assertEqual(m['totals'],{'9':1})
        self.assertEqual(m['price_sizes']['strict']['different'],1)
    def test_all(self):
        m=tally([sample(k,market=str(i%3)) for i,k in enumerate(CATS)])
        self.assertEqual(check(m),4);self.assertEqual(m['stages']['verified'],3)
        self.assertEqual(m['stages']['cost'],1);self.assertEqual(m['markets']['start'],3)
    def test_threshold(self):
        m=tally([sample(optional=i)for i in range(5)])
        self.assertEqual(check(m),5);self.assertEqual(m['stages']['two_plus'],3)
    def test_vetoes(self):
        m=tally([sample(no=s) for s in ([],['MACRO_CHIEF'],['RUG_GUARD'],['RUG_GUARD','MACRO_CHIEF'])])
        self.assertEqual(check(m),4);self.assertEqual(set(m['risk'].values()),{1})
        self.assertEqual(m['stages']['actual_macro'],1)
    def test_liquidity(self):
        m=tally([sample(no=['LIQUIDITY_WARDEN'])]);check(m)
        self.assertEqual(m['stages']['cost'],1);self.assertEqual(m['stages']['liquidity'],0)
    def test_market_count(self):
        m=tally([sample(market=None),sample(),sample()]);check(m)
        self.assertEqual(m['markets']['start'],1);self.assertEqual(m['stages']['start'],3)
    def test_foreign(self):
        for role in [*WALLET,'FAKE']:
            x=sample();x['votes'].add(role)
            with self.assertRaises(ValueError):tally([x])
    def test_invented(self):
        x=sample();x['votes'].remove('MACRO_CHIEF')
        with self.assertRaises(ValueError):tally([x])
    def test_amounts(self):
        for k,v in SIZES.items():
            for r in [None,.995,1.005,1]:
                self.assertEqual(fits(k,v,r),(k==v,False))
    def test_bad_amounts(self):
        for a in [(620000,.75,None),(420000,420000,1),(620000,750000,1.009),(820000,820000,0),(None,0,0)]:
            with self.assertRaises(ValueError):fits(*a)
    def test_corruption(self):
        for k,t in [('stages','cost'),('markets','cost'),('totals','9'),('risk','cleared'),('additional','2'),('roles','MIGRATION'),('pairs','possible'),('aligned','possible')]:
            z=tally([sample()]);z[k][t]=0
            with self.assertRaises(ValueError):check(z)
    def test_counts(self):
        for v in [True,0.5,'1',-1,2]:
            z=tally([sample()]);z['price_sizes']['all_pairs']['quotes']=v
            with self.assertRaises(ValueError):check(z)
    def test_audit(self):
        x=dict(block=1,start=1798398000,end=1798419600,complete=True,max_gap=40,issues={'candidate_records':1},ledger=tally([sample()]),
            observed=dict(n=1,tokens=1,cycles=1,missing=0,oversized=0,fields=1,both=1,priced=1))
        self.assertTrue(audit(x))
        self.assertTrue(audit(dict(x,complete=False,issues={'candidate_records':2,'wallet role':1})))
        with self.assertRaises(ValueError):audit(dict(x,complete=False,issues={'symbol':2}))
        for k,v in [('block',2),('max_gap',181),('issues',{'candidate_records':2}),('complete',1)]:
            with self.assertRaises(ValueError):audit(dict(x,**{k:v}))
if __name__=='__main__':unittest.main()
