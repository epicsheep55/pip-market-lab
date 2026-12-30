"""Synthetic fixtures. No archived prices used."""
from run import *
import unittest
class Training(unittest.TestCase):
    def records(self):
        b={}
        for i in range(1,13):
            series=[]
            for l,h in zip(cal('majors'),cal('majors')[1:]):
                c=dict(net=-100,n=5,hold_sol=12,best=10)
                series.append(dict(start=l,end=h,values={'standard':c,'stress':c.copy()}))
            b[i]=dict(history=series)
        return b
    def eligible(self):
        return {i:dict(n=100,net=100,stress=20,omitted=10,sol=0,winning=4,latest=1)for i in range(1,13)}
    def test_calendar(self):
        for g,n,month,last in [('majors',24,'2025-02','2026-08'),('solana',23,'2025-07','2026-12')]:
            self.assertEqual((len(cal(g))-1,cal(g)[6],cal(g)[-1]),(n,month,last))
    def test_missing_month(self):
        h=self.records()[1]['history']
        with self.assertRaises(ValueError):prior(h[:5],h[5]['end'])
        with self.assertRaises(ValueError):prior(h[1:7],h[5]['end'])
        with self.assertRaises(ValueError):prior(h[:3]+h[4:7],h[6]['end'])
    def test_never_sees_future(self):
        b=self.records()
        before=choices('majors',b)
        b[12]['history'][8]['values']['standard']['net']=99999
        after=choices('majors',b)
        self.assertEqual(before[:3],after[:3])
        self.assertEqual(after[3]['decision']['leader'],12)
        self.assertEqual(after[9]['decision']['leader'],1)
    def test_missing_past(self):
        b=self.records()
        b[1]['history'][0]['values']['standard']['net']=None
        t=choices('majors',b)
        self.assertEqual(t[0]['decision']['leader'],2)
        self.assertEqual(t[1]['decision']['leader'],1)
    def test_rank_controls(self):
        b=self.eligible()
        v,_=selects(b,None)
        self.assertEqual(v,dict(leader=1,positive=1,retire=1,cash=None,fixed=10,resilient=1,proof=1,exclude=13))
        for j,k,x in [(1,'n',0),(2,'net',None),(3,'stress',0),(4,'winning',2),(5,'omitted',0),(6,'stress',None),(7,'n',99),(8,'sol',100),(9,'sol',None)]:
            b[j][k]=x
        v,_=selects(b,None)
        self.assertEqual((v['leader'],v['positive'],v['resilient'],v['proof']),(3,3,7,10))
    def test_no_data_and_loss(self):
        b=self.eligible()
        for i in b:b[i]['n']=0
        self.assertIsNone(selects(b,None)[0]['leader'])
        b[2].update(net=-1,n=1)
        v,_=selects(b,None)
        self.assertEqual(v['leader'],2)
        self.assertTrue(all(v[j]is None for j in ('positive','resilient','proof','retire')))
    def test_one_month_suspension(self):
        b=self.records()
        for i,h in [(1,200),(2,100)]:
            for q in b[i]['history']:q['values']['standard']['net']=h
        b[1]['history'][6]['values']['standard']['net']=-1
        result=choices('majors',b)
        self.assertEqual([t['decision']['retire']for t in result[:3]],[1,2,1])
        self.assertEqual([t['blocked']for t in result[:3]],[None,1,None])
    def test_exclusion(self):
        g=[0]*15
        g[3]=.2;g[4]=.03
        top=g.copy();top[4]=.4
        line=canon([168,28,[g]*6+[top]])
        self.assertEqual(signals([line],'majors',10),[(168,6)])
        self.assertEqual(signals([line],'majors',13),[(168,0)])
        self.assertEqual(signals([canon([168,28,[g]*3+[None]*3+[top]])],'majors',13),[(168,None)])
class X:
    start=ts('2025-01')
    syms=['SOLUSDT']
    n=2000
    def __init__(self,prices=None):self.p=prices or {}
    def col(self,j,t,k):return self.p.get((t,k),self.p.get((t,0),10))
class Paper(unittest.TestCase):
    def sample(self,px=None,picks=None,case=m.CASES[0],rule='no_split'):
        picks=picks or [(744,0)]
        return play(X(px),{1:dict(picks=picks)},[dict(asof='2025-02',end='2025-03',decision={'a':1})],'a',rule,case)
    def test_entry_cost(self):
        z=self.sample({(744,0):1})
        self.assertEqual(z['closes'],1)
        self.assertEqual(z['net'],-8678)
        self.assertEqual(z['trades'][0][2],ts('2025-02')+3600)
        self.assertEqual(z['cost'],-z['net'])
        self.assertEqual(z['net'],z['without_trade'])
    def test_stop(self):
        for o,p in [(8,0.8),(9,0.85)]:
            z=self.sample({(747,0):o,(747,2):7})
            self.assertEqual(z['net'],m.cost(620000,p,20,3100))
            self.assertEqual(z['events']['stop'],1)
    def test_empty_or_gap(self):
        z=self.sample({(745,0):0})
        self.assertEqual(z['net'],0)
        self.assertEqual(z['events']['no_entry'],1)
        for k in (746,769):
            z=self.sample({(k,0):0},[(744,0),(800,0)])
            self.assertTrue(all(z[a]is None for a in ('net','without_trade','without_month')))
            self.assertEqual(z['closes'],0)
            self.assertEqual(z['first_gap']['unknown'],X.start+3600*k)
    def test_month_end(self):
        n=744+28*24
        z=self.sample(picks=[(744,0),(768,0),(n-25,0)])
        self.assertEqual(z['events'],dict(signals=3,time=1,overlap=1,month_end=1))
        self.assertEqual(self.sample(picks=[(n-26,0)])['closes'],1)
    def test_crosscheck(self):
        picks=[(744,0),(780,0),(816,None)]
        for case in m.CASES:
            q=m.part(X(),'test',1,picks,'2025-02','2025-03','month',case)
            z=self.sample(picks=picks,case=case)
            self.assertEqual((q['net'],q['n'],q['draw']),(z['net'],z['closes'],z['draw']))
    def test_ratchet(self):
        self.assertEqual([ceiling('example_fit',x*U)for x in [8,16,100,1000]],[8*U,16*U,50*U,100*U])
        self.assertEqual(ceiling('marginal20',100*U),32_800_000)
        for split in SPLITS:
            s=Ledger(split,m.CASES[1])
            s.sell(0,'A',1,12,'time',29.3,1)
            top=s.held
            self.assertEqual(top>0,split!='no_split')
            for j in range(1,200):
                if not s.capacity():break
                s.sell(40*j,'A',40*j+1,40*j+2,'stop',.1,1)
                self.assertEqual(s.held,top)
            self.assertEqual(s.capacity(),0)
            self.assertGreaterEqual(s.equity,s.held)
    def test_cash(self):
        z=play(X(),{},[dict(asof='2025-02',end='2025-03',decision={'cash':None})],'cash','immediate',m.CASES[1])
        self.assertEqual((z['skip'],z['net'],z['cost'],z['closes'],z['locked']),(1,0,0,0,0))
    def test_concurrent_receipt(self):
        self.assertEqual(measure([dict(begin=10,end=20),dict(begin=15,end=30)]),(2,5))
        self.assertEqual(measure([dict(begin=10,end=20),dict(begin=20,end=30)]),(1,0))
if __name__=='__main__':unittest.main()
