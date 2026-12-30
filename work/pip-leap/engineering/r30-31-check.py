"""Synthetic offline arithmetic. No provider, authorizations or execution.
Simulate all-or-none switches at fixed calendar intervals. Quotes in cents,
base in mills. Buy costs and sale fees round up. Gross sales round down.
"""
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import permutations
from math import ceil, floor
import re
import unittest

RATE=F("0.002")
A=("V","A","Q")
B=("V","B","Q")


def amount(s):
    if type(s) is not str or not re.fullmatch(r"(?:0|[1-9][0-9]{0,31})(?:\.[0-9]{1,32})?",s) or F(s)<=0:
        raise ValueError("positive fixed decimals only")
    return F(s)


def book(t,a=A,bid="10",ask="10",seen=None):
    return a,t,t if seen is None else seen,bid,ask,t+60


def select(rows,a,now):
    visible=[r for r in rows if r[0]==a and r[2]<=now]
    if not visible:
        return
    newest=max(r[1] for r in visible)
    latest=[r for r in visible if r[1]==newest]
    if not 0<=now-newest<=60 or any(r[2]<newest for r in latest):
        return
    try:
        signatures={(amount(r[3]),amount(r[4]),r[5]) for r in latest}
    except ValueError:
        return
    if len(signatures)==1:
        bid,ask,expiry=signatures.pop()
        if bid<=ask and now<=expiry:
            return bid,ask


@dataclass(frozen=True)
class State:
    cash:int=10000
    asset:tuple|None=None
    units:int=0
    fees:int=0
    gross:int=0
    switches:int=0


def nav(s,rows,t):
    if s.asset is None:
        return F(s.cash,100)
    q=select(rows,s.asset,t)
    return None if q is None else F(s.cash,100)+s.units*q[0]/1000


def rotate(s,target,gate,rows,t):
    if gate is not True or target==s.asset:
        return s
    old=select(rows,s.asset,t) if s.asset else None
    new=select(rows,target,t) if target else None
    if (s.asset and old is None) or (target and new is None):
        return s
    gross=floor(s.units*old[0]/10) if old else 0
    fee=ceil(gross*RATE)
    funds=s.cash+gross-fee
    qty=floor(funds*10/new[1]) if new else 0
    if (old and gross<=fee) or (new and qty==0):
        return s
    cost=ceil(qty*new[1]/10) if new else 0
    r=State(funds-cost,target,qty,s.fees+fee,s.gross+gross+cost,s.switches+1)
    if r.cash<0 or s.cash+gross!=r.cash+fee+cost:
        raise ValueError("conservation")
    return r


def calendar(days,cadence):
    s=State()
    for i,(t,target,rows) in enumerate(days):
        if i and t!=days[i-1][0]+86400:
            raise ValueError("calendar gap")
        if i%cadence==0:
            s=rotate(s,target,True,rows,t)
        yield s,nav(s,rows,t)


class Rotation(unittest.TestCase):
    def test_units(self):
        s=rotate(State(),A,True,[book(0,A,"3.01","3.03")],0)
        self.assertEqual((s.units,s.cash),(33003,0))
        s=rotate(s,B,True,[book(1,A,"3.07","3.08"),book(1,B,"11.10","11.11")],1)
        self.assertEqual((s.units,s.cash,s.fees,s.gross),(9099,1,21,30240))
        self.assertEqual(ceil((s.units+1)*F("11.11")/10),10111)

    def test_calendar(self):
        days=[(i*86400,t,[] if i==2 else [book(i*86400,A,str(a),str(a)),book(i*86400,B)])
              for i,(t,a) in enumerate([(A,10),(A,10),(B,10),(B,9),(A,10),(A,11)])]
        out=list(calendar(days,2))
        self.assertEqual((out[2][0].asset,out[2][1],out[-1][1]),(A,None,110))
        with self.assertRaises(ValueError):
            list(calendar(days[:2]+days[3:],2))

    def test_order(self):
        x=book(10)
        y=book(10,A,"10","11")
        for a in permutations([x,x,y,book(9)]):
            self.assertIsNone(select(a,A,10))
        self.assertEqual(select([x,x],A,10),(10,10))
        self.assertEqual(select([x,y,book(11)],A,11),(10,10))

    def test_age(self):
        late=book(999,A,"11","11",1001)
        self.assertEqual(select([book(940),late],A,1000),(10,10))
        self.assertIsNone(select([book(939),late],A,1000))
        self.assertEqual(select([book(940),late],A,1001),(11,11))
        self.assertIsNone(select([book(940),book(999,A,"10","bad")],A,1000))

    def test_gate(self):
        for bad in ("NaN","Infinity","-0","0",False,"1e309",None," 10","11"):
            self.assertIsNone(select([book(0,A,bad)],A,0))
        for gate in (None,False,1,"YES"):
            self.assertEqual(rotate(State(),A,gate,[book(0)],0),State())

    def test_identity(self):
        s=State(0,A,10000)
        self.assertIsNone(nav(s,[book(0,("other","A","Q"))],0))
        for rows in ([book(0,B)],[book(0,A)],[book(0),book(0,B,"1","100001")]):
            self.assertEqual(rotate(s,B,True,rows,0),s)

    def test_turnover(self):
        s=State()
        for i,t in enumerate((A,A,B,B,None)):
            s=rotate(s,t,True,[book(i)]+([] if i==2 else [book(i,B)]),i)
            if i==2:
                self.assertEqual(s.asset,A)
        self.assertEqual((s.cash,s.fees,s.gross,s.switches),(9960,40,39960,3))
        self.assertEqual(100*(1-RATE)**2,F("99.6004"))

    def test_rank(self):
        q={"AAA":"500000000.00000001","BBB":"500000000.00000002"}
        ordered=lambda key: sorted(q,key=lambda a:(-key(q[a]),a))
        self.assertEqual(ordered(amount),["BBB","AAA"])
        self.assertEqual(ordered(float),["AAA","BBB"])
        self.assertEqual(10*(F("10.50")-F("9.50"))*(1-RATE),F("9.98"))

    def test_spread(self):
        one=100*F("9.99")/F("10.01")*(1-RATE)
        self.assertEqual(one,F(498501,5005))
        self.assertEqual(one*(1-RATE),F(248751999,2502500))
        self.assertEqual(ceil(F("10.01")/(1-RATE)*100),1004)

    def test_unobserved(self):
        obs=("A","Q",1_000_000_000)
        worlds=[(obs,None,None,None),(obs,995000000,994000000,False),
                (obs,990000000,996000000,True)]
        self.assertEqual(len({r[0] for r in worlds}),1)
        for index in range(1,4):
            self.assertEqual(len({r[index] for r in worlds}),3)
        self.assertTrue(996000000>=995000000>996000000-2000000)


if __name__=="__main__":
    unittest.main(verbosity=2)
