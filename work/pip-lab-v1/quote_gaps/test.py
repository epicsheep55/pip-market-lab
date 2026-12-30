"""Fixed synthetic cohorts. No external inputs or operational state."""
from pathlib import Path
from decimal import Decimal as D
import sys,unittest,copy
sys.path.insert(0,str(Path(__file__).resolve().parent))
import report as r
T=1798421400
def row(offset=0,*,delta=0,amount=19,kind='bound',scale=6,clean=True,
        pool='demo',approved=False,late_state='verified_full',cycle=None):
    t=T+offset
    lot=dict(entry=620000,buy=D(str(t))-2,sale=D(str(t))-D(delta),price=D(1),
             cost=D(3000),units=amount,scale=scale,par=kind=='unbound',proceeds=640000)
    if kind=='absent':lot=None
    return dict(at=t,clean=clean,approved=approved,yes=set(r.day.reader.NAMES),pool=pool,lot=lot,
                quote_kind=kind,cycle=int(t*1000) if cycle is None else cycle,quote_state=late_state)
def anchor(**kw):return row(approved=True,**kw)
def result(*rows,group='approved',lo=900,hi=1800):
    by={}
    for x in rows:by.setdefault(x['pool'],[]).append(x)
    return r.count(r.day.reader,by,group,T,lo,hi)
class Cases(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(result()['n'],0)
        self.assertEqual(result(anchor())['first'],{'absent':1})
        self.assertEqual(result(anchor(),row(1800.001))['n'],1)
    def test_limits(self):
        for lo,hi in ((900,1800),(2700,3300)):
            for gap in [lo-0.001,lo,lo+0.001,hi-0.001,hi,hi+0.001]:
                z=result(anchor(),row(gap),lo=lo,hi=hi)
                self.assertEqual(z['availability'],{'first' if lo<=gap<=hi else 'none':1})
    def test_lower_sale(self):
        r0=result(anchor(),row(900,delta=1),row(900.001))
        self.assertEqual(r0['first'],{'sale_time':1})
        self.assertEqual(r0['availability'],{'later_only':1})
    def test_no_rescue(self):
        for c in sorted(r.CAUSES-{'verified_full'}):
            z=result(anchor(),row(950,kind='absent',late_state=c),row(1000,amount=15))
            self.assertEqual(z['rescued'],0)
            self.assertEqual(z['missing'],{c:1})
            self.assertEqual(z['visits'],{'smaller':1,'later_quote':1})
    def test_exact_after_miss(self):
        z=result(anchor(),row(950,kind='absent',late_state='skipped_sale'),row(1400),row(1600))
        self.assertEqual(z['availability'],{'later_only':1})
        self.assertEqual(z['rescued'],1)
        self.assertEqual(z['original'],{'later_quote':1})
        self.assertEqual(z['visits'],{'later_quote':1,'exact':2})
    def test_timestamp_ties(self):
        self.assertEqual(result(anchor(),row(),row(1000))['first'],{'anchor_tie':1})
        self.assertEqual(result(anchor(),row(940),row(940),row(960))['visits'],{'later_tie':2,'exact':1})
        self.assertEqual(result(anchor(),row(940),row(940))['availability'],{'none':1})
    def test_early(self):
        self.assertEqual(result(row(3600,approved=True))['n'],0)
        self.assertEqual(result(row(3599.99,approved=True))['n'],1)
        self.assertEqual(result(row(),row(1800,approved=True),row(8800))['n'],1)
    def test_rejection(self):
        for kw,code in [({'clean':False},'anchor_history'),({'scale':None},'anchor_scale'),({'kind':'absent'},'anchor_quote'),
                        ({'kind':'unbound'},'anchor_quote'),({'kind':'conflict'},'anchor_quote')]:
            self.assertEqual(result(anchor(**kw),row(980))['first'],{code:1})
        for kw,code in [({'clean':False},'later_history'),({'scale':None},'later_scale'),({'scale':9},'later_scale'),
               ({'kind':'unbound'},'later_quote'),({'kind':'conflict'},'later_quote'),({'kind':'absent'},'later_quote'),
               ({'cycle':T*1000},'cycle'),({'amount':18},'smaller'),({'amount':20},'larger')]:
            self.assertEqual(result(anchor(),row(980,**kw))['first'],{code:1})
        x=row(980);x['lot']['buy']=D(T)
        self.assertEqual(result(anchor(),x)['first'],{'unordered':1})
    def test_denominators(self):
        z=[row(kind='absent'),anchor(),row(1300),anchor(pool='B'),row(1300,pool='C')]
        self.assertEqual([result(*z,group=k)['n']for k in r.lib.GROUPS],[2,3,3])
        self.assertEqual(result(*z)['availability'],{'none':2})
        self.assertEqual(result(*z)['first'],{'anchor_tie':1,'absent':1})
    def test_no_change(self):
        d=[anchor(),row(1100),row(1300,amount=16)]
        v=copy.deepcopy(d);a=result(*d)
        self.assertEqual(d,v)
        d[-1]['lot']['proceeds']=1
        self.assertEqual(result(*d),a)
    def test_wrong_pool(self):
        a=anchor();q=row(940,pool='other')
        with self.assertRaises(ValueError):r.grade([a,q],a,q,900,1800)
    def test_reject_false(self):
        a=result(anchor(),row(1150))
        for k,v in [('n',3),('rescued',1),('original',{'bad':1}),('visits',{}),('first',{'absent':1}),
                    ('availability',{'later_only':1}),('missing',{'unknown':1})]:
            with self.assertRaises(ValueError):r.validate({**a,k:v})
if __name__=='__main__':unittest.main()
