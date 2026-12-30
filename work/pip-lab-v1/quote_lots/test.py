"""No application or market data is read. Test only synthetic observations."""
from pathlib import Path
import sys,unittest
from collections import Counter
from fractions import Fraction as F
from decimal import Decimal as D
sys.path.insert(0,str(Path(__file__).resolve().parent))
import record as code
from record import lot
sys.path.insert(0,str(code.LAB/'visits'))
from test_review import fake
read=code.day.reader
A,B=code.PERIODS[0]
def example(t=A+2,units=100,return_min=614000,amt=620000,fee=.0031,rate=1,approve=False):
    v=fake(t-1,set(read.NAMES))
    v.update(approved=approve,event='approval'if approve else'skip',
             plan=dict(amount=amt/1_000_000,gas_usd=fee))
    e=v['evidence']
    e.update(dex_id='pumpswap',quote_full=True,quote_status='verified',quote_at=t-4,exit_quote_at=t-2,
             quote_mint_in_scope=e['mint'],quote_pool=e['pair'],entry_quote_raw=amt,impact_pct=1,
             tokens_quote_raw=units,return_quote_raw=return_min,quote_usdc_price=rate)
    v['evidence_hash']=read.sha(read.enc(e))
    v['market_hash']=read.sha(read.enc(dict(version=read.VERSION,history=dict(current=read.point(v,t-1),previous=[],verified=True,flagged=False))))
    return v
def point(*args,**kw):
    v=lot.item(read.parse,example(*args,**kw))
    v['clean']=True
    return v

class Check(unittest.TestCase):
    def test_clock(self):
        self.assertEqual(10,len(code.PERIODS))
        self.assertEqual(1798493400,code.PERIODS[-1][1])
        self.assertEqual(A,1798421400)
    def test_approved(self):
        data=[point(approve=True)]
        r=code.compare(read,data,Counter(),A,B)
        self.assertEqual(r['scan']['first_approved'],1)
        for g,v in r['groups'].items():
            self.assertEqual(v['anchors'],1)
            self.assertEqual(v['checks']['late']['counts'],{'absent':1})
        for g,v in code.merge([r['groups'],r['groups']]).items():
            self.assertEqual(v['anchors'],2)
            code.validate(v)
    def test_empty(self):
        r=code.compare(read,[],Counter(),A,B)
        self.assertEqual(r['scan']['period_gap'],7200)
        self.assertEqual(r['groups']['quoted']['anchors'],0)
        self.assertEqual(r['groups']['quoted']['checks']['quarter']['since_request']['minimum'],None)
    def test_wrong_market(self):
        v=example()
        v['evidence']['dex_id']='unknown'
        self.assertEqual(lot.read_view(v)[0],'binding')
    def test_chronology(self):
        anchor=point()
        x=point(A+902)
        y=point(A+1802)
        outcome=lambda values:lot.compare([anchor,*values],anchor,900,1800)['outcome']
        for t,expected in [(901,'absent'),(902,'same_bound_unproven'),(1802,'same_bound_unproven'),(1803,'absent')]:
            self.assertEqual(outcome([point(A+t)]),expected)
        self.assertEqual(outcome([x,x,y]),'later_tie')
        self.assertEqual(outcome([dict(x,lot=None),y]),'later_quote')
        self.assertEqual(outcome([dict(x,clean=False),y]),'later_history')
        self.assertEqual(outcome([dict(x,cycle=anchor['cycle']),y]),'cycle')
        self.assertEqual(outcome([dict(x,lot=dict(x['lot'],buy=D(A))),y]),'unordered')
        self.assertEqual(outcome([anchor,x]),'anchor_tie')
    def test_exactness(self):
        a=point()
        for qty,expected in [(99,'smaller'),(100,'same'),(101,'larger')]:
            v=point(A+1100,qty,700000)
            q=lot.compare([a,v],a,900,1800)
            self.assertEqual(q['outcome'],expected if qty>100 else expected+'_bound_covers')
            self.assertEqual((q['since_request'],q['since_record']),(1100,1096))
    def test_precision(self):
        for fee in (0,.0031,.00310001,.01):
            for rate0 in (1,1.005,None):
                for rate1 in (1,.995,None):
                    for amount in (420000,620000,793800,800000,820000):
                        for back in (626199,626200,626201,629000):
                            o=point(amt=amount,fee=fee,rate=rate0)['lot']
                            n=point(amt=420000,fee=.0031,rate=rate1,return_min=back)['lot']
                            tag,cap,covers,par=lot.relation(o,n)
                            usd=amount*max(F(1),F(str(rate0 or 1)))+1000000*F(str(fee))+3100
                            self.assertEqual(covers,back*min(F(1),F(str(rate1 or 1)))>usd)
                            self.assertEqual(cap,usd<=800000)
                            self.assertEqual(par=='assumed',None in (rate0,rate1))
    def test_malformed(self):
        for field,value in [('quote_at',A+1),('exit_quote_at',A+3),('return_quote_raw',True),('return_quote_raw',2**64),
                             ('quote_status','demo'),('quote_full',1),('quote_mint_in_scope','unknown'),
                             ('impact_pct',1.0001),('quote_usdc_price',.994),('entry_quote_raw',750000)]:
            x=example()
            x['evidence'][field]=value
            self.assertIsNone(lot.read_view(x)[1])
        for field in ['gas_usd','amount']:
            x=example()
            del x['plan'][field]
            self.assertIsNone(lot.read_view(x)[1])
        x=example();del x['evidence']['quote_usdc_price']
        self.assertIsNone(lot.read_view(x)[1])
    def test_dup(self):
        d=point()
        s=code.compare(read,[d,d],Counter(),A,B)['scan']
        self.assertEqual(s['rows'],0)
        self.assertEqual(s['excluded'],{'duplicate':2})
    def test_missing_anchor(self):
        x=point(approve=True)
        x.update(lot=None,grade='age')
        y=point(A+1100)
        d=code.compare(read,[x,y],Counter(),A,B)
        self.assertEqual(d['groups']['approved']['checks']['quarter']['counts'],{'anchor_quote':1})
        self.assertEqual(d['groups']['quoted']['checks']['quarter']['counts'],{'anchor_history':1})
    def test_tickets(self):
        x=example(approve=True)
        e=x['evidence']
        e['quote_status']='paused'
        x['evidence_hash']=read.sha(read.enc(e))
        p=lot.item(read.parse,x)
        g=code.compare(read,[p],Counter(),A,B)['groups']['approved']
        self.assertEqual(g['proposed'],{'range':1,'within_62':1})
        self.assertEqual(g['profiles'],{'missing':1})
        for value in [False,.0000001,1.0000001,None,'x']:
            self.assertIsNone(lot.principal({'plan':{'amount':value}}))
    def test_budget(self):
        o=point(amt=800000)
        x=point(A+930,return_min=810000)
        self.assertEqual(lot.compare([o,x],o,900,1800)['outcome'],'same_outside')
    def test_scale(self):
        u,v=point(),point(A+905)
        u['lot']['scale']=5
        v['lot']['scale']=6
        self.assertEqual(lot.compare([u,v],u,900,1800)['outcome'],'scale_mismatch')
        x=example()
        for s in (True,-1,256,0.5,'6'):
            x['evidence']['mint_decimals']=s
            self.assertEqual(lot.read_view(x)[0],'scale')
    def test_subcent_boundary(self):
        a=point(amt=800000,fee=0)['lot']
        b=point(A+1200,fee=1e-200,return_min=800001)['lot']
        self.assertFalse(lot.relation(a,b)[1])
        b['proceeds']=800000
        self.assertFalse(lot.relation(a,b)[2])
    def test_false_approval(self):
        g=code.compare(read,[point(approve=True)],Counter(),A,B)['groups']['approved']
        g['negative']['RUG_GUARD']=1
        with self.assertRaises(ValueError):code.validate(g,'approved')
        g['negative'].clear()
        g['checks']['quarter']['counts']={'new_outcome':1}
        with self.assertRaises(ValueError):code.validate(g,'approved')
    def test_malformed_counts(self):
        d=code.compare(read,[point()],Counter(),A,B)
        x=d['groups']['risk']
        x['checks']['quarter']['attempts']+=1
        with self.assertRaises(ValueError):code.validate(x)
if __name__=='__main__':unittest.main()
