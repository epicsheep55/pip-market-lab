"""Synthetic challenges only."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import D,U,Obs,date,FIRST,START_MS,DAY_MS,observation,check
from rank import group,rectangle,median28,signals,select,Leaders
from replay import Book,INITIAL,M,Lot,FrozenExit,debit_index,sale_price
from proof import explain
from fractions import Fraction as Q
from collections import Counter
from itertools import product,combinations
import unittest

MON=date(2024,1,1)
ALL=U
def testpanel():
    data = {}
    for j in range(-29,16):
        d=MON+j*D
        data[d]={}
        for i,c in enumerate(ALL):
            level=Q(100) if j<=-9 else Q(101)
            data[d][c]=Obs(level,level+1,level-1,level,Q((20-i)*1_000_000))
    return data

def book(mode='liquid',paycheck=None):
    p=testpanel()
    minimum={c:5*M for c in U}
    a=Book(p,signals(p),minimum,'later/20/'+mode)
    a.start=MON
    a.end=MON+13*D
    return a

class Inputs(unittest.TestCase):
    def test_inputs(self):
        row=[FIRST.isoformat(),'1.00000000','2.00000000','0.50000000','1.50000000']
        support=[str(START_MS),'2.00000000',str(START_MS+DAY_MS-1),'4']
        self.assertEqual(observation(FIRST,0,row,support).low,Q(1,2))
        for field,value in ((0,'2021-01-01'),(1,'0.40000000'),(2,'1.10000000'),(3,'-1.00000000'),(4,'NaN')):
            r=row[:];r[field]=value
            with self.assertRaises(ValueError):observation(FIRST,0,r,support)
        for field,value in ((0,'1000'),(1,'0.00000000'),(2,'1'),(3,'0')):
            r=support[:];r[field]=value
            with self.assertRaises(ValueError):observation(FIRST,0,row,r)
    def test_sample(self):
        p=testpanel()
        for i in range(28):
            p[MON-(2+i)*D]['BTC']=Obs(Q(5),Q(6),Q(4),Q(5),Q(i+1))
        b=signals(p)(MON)
        self.assertEqual(b.bounds['BTC'],(Q(58),Q(87),Q(145,2)))
        self.assertEqual(b.returns['BTC'],1)
        with self.assertRaises(ValueError):median28([Q(1)]*29)
    def test_bounds(self):
        # Every possible completion of this four-level set fits the outer bound.
        x=[Obs(Q(3),Q(4),Q(1),Q(3),Q(i+1)) for i in range(4)]*7
        a,b,_=rectangle(x)
        for choice in product((1,2,4),repeat=4):
            values=sorted([q*o.volume for q,o in zip(choice*7,x,strict=True)])
            self.assertTrue(a<=(values[13]+values[14])/2<=b)
    def test_clock(self):
        p=testpanel()
        f=signals(p)(MON)
        self.assertEqual(select(f,'liquid'),U[:3])
        self.assertEqual(f.returns['BTC'],Q(101,100))
        for k in (-30,-1,0,1):
            p[MON+k*D]={}
            self.assertEqual(f,signals(p)(MON))
        p[MON-9*D]['ADA']=Obs(Q(110),Q(111),Q(109),Q(110),Q(20_000_000))
        self.assertNotEqual(f,signals(p)(MON))
        with self.assertRaises(ValueError):signals(p)(MON+D)
    def test_anchor(self):
        p=testpanel()
        p[MON-2*D]['XRP']=Obs(Q(100),Q(198),Q(99),Q(198),Q(11_000_000))
        f=signals(p)(MON)
        self.assertTrue(f.certified)
        self.assertNotIn('XRP',select(f,'liquid'))
        self.assertIn('XRP',select(f,'matched'))
        self.assertEqual(explain(f)[0],1)
    def test_tied(self):
        b={c:(Q(9-i),Q(9-i),Q(9-i)) for i,c in enumerate(U[:7])}
        b[U[6]]=(Q(3),Q(4),Q(7,2))
        r={c:Q(2) for c in b}
        f=Leaders(b,*group(b),r)
        self.assertFalse(f.certified)
        self.assertIsNone(select(f,'liquid'))
        self.assertIsNone(select(f,'matched'))
        self.assertEqual(explain(f),(2,[U[:3]]))
        r[U[6]]=3
        self.assertEqual(len(explain(f)[1]),2)
        self.assertEqual(len(select(f,'all')),3)
        self.assertNotIn(U[6],select(f,'mid'))
    def test_broad_box(self):
        b={c:(Q(1),Q(3),Q(2)) for c in U}
        r={c:Q(1) for c in b}
        f=Leaders(b,*group(b),r)
        self.assertEqual(explain(f),(924,[()]))
        self.assertEqual(select(f,'all'),())
    def test_paused(self):
        a=book()
        a.advance(MON)
        self.assertEqual(len(a.holdings),3)
        for k in range(-22,6):
            for c in U:
                a.panel[MON+k*D][c]=Obs(Q(100),Q(101),Q(99),Q(100),Q(2_000_000))
        a.advance(MON+7*D)
        self.assertEqual(a.triggers[-1][-1],'-')
        self.assertEqual(len(a.holdings),3)
        self.assertEqual(a.sales,[])
    def test_omission(self):
        a=book()
        a.drop='ADA'
        a.advance(MON)
        self.assertEqual(a.triggers[-1][-1],'ATOM BNB BTC')
        b=book()
        b.skip=(MON,'ADA')
        b.advance(MON)
        self.assertEqual(b.triggers[-1][-1],'ADA ATOM BNB')
        self.assertEqual(set(b.holdings),{'ATOM','BNB'})

class Ledger(unittest.TestCase):
    def test_budget(self):
        for n in range(0,100000,317):
            for b in (20,50):
                cash=INITIAL+n
                debit,principal=debit_index(cash,Q(b,10_000))
                self.assertEqual(debit,cash*775//100_000_000*10_000)
                self.assertEqual(principal,debit*10_000//(10_000+b))
                gross,credit=sale_price(Lot(MON,Q(123),debit,principal),Q(b,10_000),Q(127))
                self.assertEqual(gross,principal*127//123)
                self.assertEqual(credit,gross*(10_000-b)//10_000)
    def test_broken_cap(self):
        a=book()
        a.panel[MON-2*D]['ADA']=Obs(Q(101),Q(101),Q(101),Q(101),Q(10))
        a.advance(MON)
        self.assertEqual(a.denials,[(MON,'ADA')])
        self.assertTrue('ATOM' in a.holdings)
        self.assertFalse('BTC' in a.holdings)
        p=a.panel[MON-D]['ATOM']
        a.panel[MON-D]['ATOM']=p._replace(volume=Q(1))
        a.panel[MON+D]['ATOM']=p._replace(open=Q(66),low=Q(62))
        with self.assertRaises(FrozenExit):a.advance(MON+D)
        self.assertIn('ATOM',a.holdings)
        self.assertFalse(a.sales)
    def test_same_day_turnover(self):
        a=book()
        p=a.panel[MON-2*D]['ADA']
        a.panel[MON-2*D]['ADA']=p._replace(volume=Q(3500))
        a.panel[MON]['ADA']=p._replace(low=Q(61))
        with self.assertRaises(FrozenExit):a.advance(MON)
        self.assertIn('ADA',a.holdings)
    def test_minimum(self):
        a=book()
        a.minimum['ADA']=3100*M
        a.advance(MON)
        self.assertEqual(a.denials,[(MON,'ADA')])
        self.assertEqual(len(a.holdings),2)
    def test_same_day(self):
        for mode in ('liquid','low'):
            a=book(mode)
            a.panel[MON]['ADA']=a.panel[MON]['ADA']._replace(low=Q(70))
            a.advance(MON)
            r=a.sales[0]
            self.assertEqual(r.bought,r.sold)
            g=r.principal*85//100 if mode=='liquid' else r.principal*70//101
            self.assertEqual((r.kind,r.gross),('stop',g))
    def test_equality(self):
        a=book()
        a.panel[MON]['ADA']=a.panel[MON]['ADA']._replace(low=Q(101*85,100))
        a.advance(MON)
        self.assertEqual(a.sales[0].kind,'stop')
    def test_overnight_gap(self):
        a=book()
        a.advance(MON)
        a.panel[MON+7*D]['ADA']=a.panel[MON]['ADA']._replace(open=Q(55),low=Q(54))
        a.advance(MON+7*D)
        r=a.sales[0]
        self.assertEqual((r.kind,r.gross),('gap',r.principal*55//101))
        self.assertNotIn('ADA',a.holdings)
    def test_passive(self):
        a=book('hold')
        a.panel[MON+D]['ETH']=a.panel[MON]['ETH']._replace(open=Q(70),low=Q(65))
        a.run()
        self.assertEqual({r.ticker for r in a.sales},{'BTC','ETH','BNB'})
        self.assertEqual({r.kind for r in a.sales},{'final'})
        self.assertEqual(len(a.triggers),0)
    def test_withdrawal(self):
        b=book('pay')
        b.today=date(2024,1,31)
        b.sold=set()
        b.panel[b.today]=b.panel[MON]
        b.holdings['ADA']=Lot(MON,Q(1),3100*M,3090*M)
        b.eod()
        self.assertEqual(b.outside,0)
        b.settled+=101*M+34999
        b.eod()
        self.assertEqual(b.outside,101*M+30000)
        self.assertEqual(b.settled,INITIAL+4999)
        b.settled+=5000*M
        b.eod()
        self.assertEqual(b.outside,4101*M+30000)
    def test_rotation(self):
        a=book()
        a.run()
        self.assertEqual(len(a.sales),3)
        self.assertEqual({r.kind for r in a.sales},{'rotate'})
        self.assertEqual(a.summary[1:4],(3,3,0))
        self.assertEqual(a.sales[0].sold,MON+7*D)
        self.assertEqual(a.omissions(),('ADA',(MON,'ADA')))
    def test_reserved_cash(self):
        b=book()
        b.advance(MON)
        self.assertEqual(b.free(),INITIAL-3*3100*M)
        self.assertEqual(b.history[0][3],3*3100*M)
        self.assertLess(b.history[0][4],INITIAL)
        self.assertEqual(b.settled,INITIAL)
        b.end=MON+6*D
        b.panel[b.end]['ADA']=b.panel[b.end]['ADA']._replace(low=Q(50))
        b.advance(b.end)
        self.assertEqual([r.kind for r in b.sales],['stop','final','final'])

if __name__=='__main__':
    unittest.main()
