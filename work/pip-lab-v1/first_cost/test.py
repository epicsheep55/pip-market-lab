"""Artificial rates, observations, selections and corruption tests. No network or API access."""
import unittest,copy,sys,math
from pathlib import Path
from collections import Counter
from decimal import Decimal as D
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bound as x
import collect_first as api

def costs(c):
    sol,w,count,extra=c
    sizes=([w,165][:count]+([extra]if extra else []))
    dev=D(sol)/D(1000000000)
    fee=50000*dev
    setup=sum((128+size)*2575*dev for size in sizes)
    full=fee+setup
    # Solve the strict inequality for minimum principal, rather than test a particular maximum.
    minp=max(420000,int(((D('.85')*full+fee)/D('.12'))*1000000)+1,math.ceil(fee*40*1000000))
    maxp=int((D('.82')-full)*1000000)
    return minp,maxp
def row(name,at,approved=False,risk=False,p=620000,quote='bound',clean=True,venue='pumpswap'):
    pool=('a','test',name,venue,'program')
    return dict(pool=pool,at=at,approved=approved,
        yes=set(range(10 if approved else 7 if risk else 6)),denomination=name,clean=clean,
        proposed=p,lot=(dict(entry=p,par=quote=='unbound',price=D(1),proceeds=p)if quote in ('bound','unbound')else None),quote_kind=quote)
def groups():
    v={}
    for r in (row('direct',1,quote='unavailable',p=None),row('direct',2,True),row('direct',3,True),
              row('wrapped',1,risk=True,quote='missing'),row('wrapped',2,True,quote='unbound',clean=False),
              row('wrapped',2,True,p=820000),row('other',3,True,quote='unsupported'),
              row('wrapped',1,False,quote='unavailable',venue='another')):
        v.setdefault(r['pool'],[]).append(r)
    return v
class Cases(unittest.TestCase):
    def test_width(self):
        self.assertEqual(len(set(map(x.name,x.CASES))),54)
    def test_bounds(self):
        for case in x.CASES:
            lo,hi=costs(case)
            self.assertEqual(x.limit(case)[2],hi)
            for p in (420000,620000,820000,700000,lo-1,lo,hi,hi+1,*range(420000,820001,3001)):
                if not 420000<=p<=820000:continue
                code='impossible' if min(hi,p)<lo else 'smaller'if p>hi else 'room'
                self.assertEqual(x.test(p,case),code)
    def test_double(self):
        for w in (165,170):
            self.assertEqual(x.test(820000,(60,w,2,90)),'impossible')
            self.assertEqual(x.test(620000,(60,w,1,90)),'room')
            self.assertEqual(x.test(820000,(60,w,2,0)),'smaller')
            self.assertEqual(x.test(620000,(60,w,2,0)),'impossible')
    def test_worse(self):
        for plan in range(420000,820001,10000):
            for c in x.CASES:
                if c[-1]==160:continue
                up=(*c[:3],90 if not c[-1]else 160)
                self.assertLessEqual(x.LABELS.index(x.test(plan,up)),x.LABELS.index(x.test(plan,c)))
    def test_unknown(self):
        for target in [True,None,419999,820001,0,'420000',420000.0]:
            self.assertEqual(x.test(target,(60,170,1,90)),'unknown')
    def test_reject(self):
        for c in [(0,165,1,90),(60,170,True,90),(60,170,1,True),(60,170,1.0,90)]:
            with self.assertRaises(ValueError):x.limit(c)

class Selection(unittest.TestCase):
    def parent(self):
        v=groups();a=x.sample(v,{0,1})
        b=api.base.prices.count_groups(type('Guard',(),dict(VETOES=[0,1])),v,0,10,{})
        return a,b
    def test_selection_and_repeats(self):
        out,b=self.parent()
        api.day.fixed_only(out)
        x.matches(out,b)
        self.assertEqual([out['approved'][k]['n']for k in x.KINDS],[1,1,1,0])
        self.assertEqual([out['all_approvals'][k]['n']for k in x.KINDS],[2,2,1,0])
        self.assertEqual(out['first']['usdc']['plans'],{'unknown':1})
        self.assertEqual(out['approved']['wrapped']['recorded'],{'tie':1})
        self.assertEqual(out['first']['wrapped']['recorded'],{'missing':1})
        self.assertEqual(out['all_approvals']['wrapped']['recorded'],{'tie':2})
        self.assertEqual(out['quoted']['elsewhere']['n'],0)
        self.assertEqual(out['first']['elsewhere']['n'],1)
    def test_unusable_history(self):
        v=row('wrapped',1,True,clean=False)
        out=x.sample({v['pool']:[v]},{0,1})
        self.assertEqual(out['approved']['wrapped']['recorded'],{'history':1})
    def test_empty(self):
        a=x.sample({},{0,1})
        api.day.fixed_only(a)
        self.assertEqual(sum(x.project(a)['risk']['usdc'][x.name(x.CASES[0])].values()),0)
    def test_combine(self):
        a,b=self.parent()
        double=x.merge([a,a]);api.day.fixed_only(double)
        x.matches(double,api.base.merge([b,b]))
        cells=x.project(double)
        api.day.fixed_only(cells)
        self.assertEqual(cells['all_approvals']['usdc']['s60_w165_n1_t90']['room'],4)
    def test_bad(self):
        for mode in range(6):
            a,b=self.parent();q=a['approved']['usdc']
            if mode==0:q['n']+=1
            if mode==1:q['recorded']={'history':1}
            if mode==2:q['plans']={'p110000':1}
            if mode==3:q['plans']={'p620000':True}
            if mode==4:a.pop('risk')
            if mode==5:q['plans']={'p420000':1}
            with self.assertRaises(ValueError):x.matches(a,b)
    def test_out_of_order(self):
        v=groups()
        for r in v.values():r.reverse()
        with self.assertRaises(ValueError):x.sample(v,{0,1})
    def test_sealed_parent_recompute(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        sample=groups();offset=api.base.BLOCKS[0][0]
        for row_group in sample.values():
            for q in row_group:q['at']+=offset
        reader=SimpleNamespace(parse=lambda x:x,source=lambda a,b:([],{}),VETOES=[0,1])
        old=reader.parse
        base=api.base
        from_parent=base.prices.count_groups(reader,sample,*base.BLOCKS[0],{})
        with patch.object(api.day.gate,'visits',return_value=reader),patch.object(base.lot,'prepare',return_value=(sample,{})):
            out=api.compute(0,from_parent)
            self.assertEqual(out,self.parent()[0])
            self.assertIs(reader.parse,old)
            from_parent['scan']['rows']+=1
            with self.assertRaises(ValueError):api.compute(0,from_parent)
            self.assertIs(reader.parse,old)
    def test_same_counts_wrong_size(self):
        a,b=self.parent()
        a['first']['usdc']['plans']={'p621000':1}
        with self.assertRaises(ValueError):x.matches(a,b)
    def test_record_width(self):
        a,b=self.parent()
        ap=api.day.reader.enc(a)
        restored=api.json.loads(ap)
        x.matches(restored,b)
        self.assertEqual(api.day.reader.enc(restored),ap)
    def test_narrow_win(self):
        for case in x.CASES:
            low,high=costs(case)
            if low>high:continue
            self.assertEqual(x.test(low,case),'room')
            self.assertEqual(x.test(high,case),'room')
            if low>420000:self.assertEqual(x.test(low-1,case),'impossible')
            if high<820000:self.assertEqual(x.test(high+1,case),'smaller')
    def test_methods(self):
        m=api.method()
        self.assertEqual(len(m['cases']),54)
        self.assertEqual(m['source'],api.LOCK)
        with self.assertRaises(ValueError):api.day.confirmed(api.SOURCE/'Design.json','f'*64)
if __name__=='__main__':unittest.main()
