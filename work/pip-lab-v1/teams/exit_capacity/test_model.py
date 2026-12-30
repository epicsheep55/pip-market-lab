"""Offline failure, causality, conservation and rounding tests. No market data loading."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from source import *
from book import *
from measure import *
import random
import unittest

S=Scenario(1,10,"patient")
U=Scenario(1,10,"immediate")
T=Scenario(3,10,"patient")
R=Pair(CENT,Z(1),Z(1),Z("1e9"),CENT,Z("1e12"))
REGULAR={s:R for s in COINS}
FRESH=Bar(Z(100),Z(102),Z(99),Z(100),Z(100000),Z(10000000))
W=START+32*H


def demo():
    b={s:{t:FRESH for t in range(START-168*H,W+H,H)} for s in COINS}
    sig={x:None for x in range(START,W,6*H)}
    sig[START]="SOL"
    return b,sig


def vary(row,i,**args):
    t=START+i*H
    row[t]=row[t]._replace(**{k:Z(v) for k,v in args.items()})


class Mechanics(unittest.TestCase):
    def test_grid(self):
        self.assertEqual(ticked(R,Z("13.25"),10,True),Z("13.27"))
        self.assertEqual(ticked(R,Z("13.25"),10),Z("13.23"))
        self.assertFalse(legal(R,Z("13.254"),Z("1")))
        self.assertFalse(legal(R,Z("13.25"),Z(".99")))
    def test_lot(self):
        self.assertEqual(order(R,Z(100),FRESH.trade,Z(3100),10).units,30)
        self.assertEqual(order(R,Z(100),FRESH.trade,Z(3100),10).debit,Z("3006.003"))
        self.assertEqual(order(R,Z(100),Z(300300),Z(3100),10).reject,"")
        self.assertEqual(order(R,Z(100),Z("300299.99"),Z(3100),10).reject,"turnover")
        self.assertEqual(order(R._replace(min_value=Z(2900)),Z(100),FRESH.trade,Z(3100),10).reject,"stop_lot")
    def test_dust(self):
        r=R._replace(base_min=Z(3),min_value=Z(32))
        self.assertEqual(offer(r,Z(10),Z(10),Z(90)),6)
        self.assertEqual(offer(r,Z(10),Z(7),Z(60)),0)
        self.assertEqual(offer(r,Z(10),Z(4),Z("39.99")),0)
        self.assertEqual(offer(r,Z(10),Z(4),Z("40")),4)
        self.assertEqual(offer(r,Z(8),Z(3),None),0)
        self.assertEqual(offer(r,Z(0),Z(4),None),0)
        with self.assertRaises(ValueError):offer(r,Z(9),Z("3.1"),None)
    def test_exhaustive_piece(self):
        rng=random.Random(220)
        for i in range(350):
            r=R._replace(base_min=Z(rng.randint(1,3)),lot=Z(".1"),min_value=Z(rng.randint(1,24)))
            px=Z(rng.randint(1,2780))/100
            total=Z(rng.randint(1,90))/10
            cap=Z(rng.randint(0,3000))/100
            valid=[]
            for step in range(1,int(total*10)+1):
                n=Z(step)/10
                if n*px<=cap and legal(r,px,n) and (n==total or legal(r,px,total-n)):
                    valid.append(n)
            self.assertEqual(offer(r,px,total,cap),max(valid,default=ZERO))
    def test_allowance(self):
        cash=Allowance({"SOL":FRESH,"BNB":FRESH})
        self.assertEqual(cash.left["SOL"],Z(100000))
        cash.spend("SOL",Z(25000))
        self.assertEqual(cash.left["BNB"],Z(100000))
        with self.assertRaises(ValueError):cash.spend("SOL",Z(75001))
        cash.spend("SOL",Z(75000))
        self.assertEqual(cash.left["SOL"],ZERO)
    def test_screen(self):
        b,sig=demo()
        self.assertIsNone(choose(b,START))
        for s in COINS[:5]:
            vary(b[s],-1,c=101)
        self.assertEqual(choose(b,START),"BNB")
        vary(b["ETH"],-1,c=103)
        self.assertEqual(choose(b,START),"ETH")
        vary(b["BTC"],0,c=9999)
        self.assertEqual(choose(b,START),"ETH")
        for s in COINS[:5]:
            vary(b[s],-1,c=100)
        vary(b["SOL"],-1,c=80)
        self.assertEqual(choose(b,START),"SOL")
        del b["BTC"][START-165*H]
        with self.assertRaises(KeyError):choose(b,START)


class Schedule(unittest.TestCase):
    def test_call_and_nominal(self):
        b,sig=demo()
        x=play(S,b,REGULAR,sig,W)
        self.assertEqual(len(x.buys),1)
        self.assertEqual(x.buys[0].E,START+H)
        self.assertEqual(x.fills[0].t,START+25*H)
        self.assertEqual(x.fills[0].net,Z("-12"))
        self.assertEqual(x.points[W-H].settled,Z(39988))
        self.assertFalse(x.points[W-H].positions)
        self.assertEqual(x.points[W-H].mark,x.points[W-H].cash)
        self.assertEqual(cycles(x)[0]["delay"],0)
    def test_cap_both_phases(self):
        for k in [-1,0]:
            b,sig=demo()
            vary(b["SOL"],k,trade=200000)
            q=play(U,b,REGULAR,sig,W)
            self.assertFalse(q.buys)
            self.assertIn("turnover",q.scans[0].state)
    def test_delayed_stop(self):
        b,sig=demo()
        vary(b["SOL"],1,l=80,trade=80100)
        vary(b["SOL"],2,o=80,l=61,c=92,trade=120000)
        vary(b["SOL"],3,o=61,l=54,c=95,trade=150000)
        vary(b["SOL"],4,o=91)
        x=play(S,b,REGULAR,sig,W)
        self.assertEqual([f.qty for f in x.fills],[10,19,1])
        self.assertEqual([f.t for f in x.fills],[START+j*H for j in (2,3,4)])
        self.assertEqual([f.left for f in x.fills],[20,1,0])
        self.assertTrue(all(f.reason=="stop" for f in x.fills))
        self.assertTrue(cycles(x)[0]["return_fraction"]<Z("-.15"))
        self.assertEqual(cycles(x)[0]["delay"],2)
        self.assertEqual(x.points[START+2*H].basis,Z("2004.002"))
        self.assertEqual(x.points[START+2*H].queued,1)
        self.assertEqual(x.points[START+4*H].queued,0)
        self.assertEqual(sum(f.net for f in x.fills),x.points[W-H].settled-STARTING)
        self.assertTrue(all(x.qty*x.sell<=x.limit for x in x.fills))
        u=play(U,b,REGULAR,sig,W)
        self.assertEqual(u.fills[0].qty,30)
        self.assertEqual(u.fills[0].reason,"stop")
        self.assertEqual(u.fills[0].raw_exit,80)
        self.assertEqual(len(u.fills),1)
    def test_same_hour_does_not_trigger(self):
        b,sig=demo()
        vary(b["SOL"],24,l=99)
        vary(b["SOL"],25,l=10,c=10,trade=1)
        x=play(S,b,REGULAR,sig,W)
        self.assertEqual(x.fills[0].reason,"time")
        self.assertEqual(x.fills[0].qty,30)
        self.assertEqual(x.fills[0].raw_exit,100)
        vary(b["SOL"],24,l=40)
        x=play(S,b,REGULAR,sig,W)
        self.assertEqual(x.fills[0].reason,"stop")
        self.assertEqual(x.fills[0].raw_exit,100)
    def test_cap_prev_only(self):
        b,sig=demo()
        vary(b["SOL"],24,trade=150000)
        vary(b["SOL"],25,trade=4000)
        vary(b["SOL"],26,trade=200000)
        x=play(S,b,REGULAR,sig,W)
        self.assertEqual([x.qty for x in x.fills],[15,0,15])
        first=x.fills[0]
        vary(b["SOL"],25,l=30,trade=400000,c=30)
        x=play(S,b,REGULAR,sig,W)
        self.assertEqual(first,x.fills[0])
        self.assertEqual(len(x.fills),2)
        self.assertEqual(x.fills[1].reason,"time")
    def test_holds_and_capacity(self):
        b,sig=demo()
        sig[START+6*H]="SOL"
        sig[START+12*H]="ETH"
        sig[START+18*H]="BTC"
        sig[START+24*H]="BNB"
        sig[START+30*H]="SOL"
        for i in range(24,29):
            vary(b["SOL"],i,trade=1)
        x=play(T,b,REGULAR,sig,W)
        self.assertEqual([x.state for x in x.scans],["accepted","held","accepted","accepted","full","full"])
        self.assertEqual(x.points[START+29*H].queued,1)
        self.assertFalse(x.points[START+30*H].queued)
        self.assertEqual(len(x.buys),3)
        self.assertEqual(len(x.fills),6)
    def test_no_forced_exit(self):
        b,sig=demo()
        vary(b["SOL"],24,trade=150000)
        x=play(S,b,REGULAR,sig,START+26*H)
        self.assertEqual(x.fills[0].left,15)
        self.assertEqual(x.points[START+25*H].settled,Z(39994))
        self.assertEqual(x.points[START+25*H].queued_basis,Z("1503.0015"))
        self.assertEqual(x.points[START+25*H].positions,1)
        self.assertFalse(cycles(x)[0]["sold_out"])
        self.assertEqual(x.held[0].qty,15)
    def test_nonsalable_mark(self):
        b,sig=demo()
        vary(b["SOL"],1,c=".001",l=".001")
        x=play(S,b,REGULAR,sig,W)
        self.assertIsNone(x.points[START+H].mark)
        self.assertIsNone(drawdowns(list(x.points.values()),"mark")["dd"])
    def test_passive_cap(self):
        b,sig=demo()
        vary(b["SOL"],7,trade=75000)
        ref,parts=passive(S,b,REGULAR,W)
        self.assertEqual(ref.reason,"ok")
        self.assertEqual(len(parts),2)
        self.assertEqual(ref.value,Z(-12))
        vary(b["SOL"],-1,trade=1)
        self.assertEqual(passive(S,b,REGULAR,W)[0].reason,"blocked")
    def test_missing(self):
        b,sig=demo()
        del b["SOL"][START+4*H]
        with self.assertRaises(KeyError):play(S,b,REGULAR,sig,W)
    def test_drawdown(self):
        data=[Point(START+i*H,Z(x),Z(x),Z(x),0,0,0,0) for i,x in enumerate((100,90,200,185))]
        m=drawdowns(data,"settled")
        self.assertEqual(m["dd"],15)
        self.assertEqual(m["dd_fraction"],Z(".1"))
        self.assertNotEqual(m["dd_to"],m["frac_to"])


class Integrity(unittest.TestCase):
    def test_strict(self):
        header=b"epoch,open,high,low,close,volume,turnover\n"
        a=f"{START},100,102,99,101,3,302\n".encode("ascii")
        b=f"{START+H},100,102,99,101,3,302\n".encode("ascii")
        self.assertEqual(len(decode(header+a+b,START,START+2*H)),2)
        for k in (a,b,a+a,b+a,b+b,a+b+a,a+b[:-1],a+b.replace(b"302",b"999"),a+b.replace(b"101",b"103"),
                  a+b.replace(b"302",b"NaN"),a+b.replace(b"302",b"0"),a+b.replace(b"302",b"302,302")):
            with self.assertRaises(ValueError): decode(header+k,START,START+2*H)
    def test_cutoff(self):
        b,sig=demo()
        a=decide(END-25*H,None,STARTING,{},1,b,REGULAR,10)
        self.assertEqual(a[1],"late")
    def test_gap_trigger_stays(self):
        p=Open(START,"BNB",START+H,Z("101"),Z("100"),Z(10),Z(10))
        p.trigger(START+H,Z(1))
        self.assertIsNone(p.due)
        p.trigger(START+2*H,Z("85.85"))
        p.trigger(START+3*H,Z("85.85"))
        self.assertEqual(p.due,START+2*H)


if __name__=="__main__":
    unittest.main(verbosity=2)
