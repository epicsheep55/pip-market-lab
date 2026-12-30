"""Check transition points using exact fractions of dollars instead of integer cost units."""
from fractions import Fraction as F
import importlib.util
from pathlib import Path
import json, hashlib, sys, unittest

ROOT=Path(__file__).parent
spec=importlib.util.spec_from_file_location("trial",ROOT/"limits.py")
trial=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=trial
spec.loader.exec_module(trial)
from trial import amounts, Case
def reference(c):
    price=F(c.price,100)
    usd=F(c.rate,10000)
    low,high=min(1,usd),max(1,usd)
    cost=lambda lam: F(lam,10**9)*price
    deposits=lambda size:(128+size)*2575
    target,bridge=deposits(c.width),deposits(165)
    f=cost(c.fee)
    g=cost(50000)
    cap=F(82,100)
    micro=10**6
    floor=-(-420000//low)
    if F(floor,micro)*high+g+cost(5000000)>cap:
        return 'preliminary',None
    desired=int(c.plan/usd)
    def resized(lam):
        available=cap-cost(lam)-g
        n=min(max(floor,desired),int(available*micro/high))
        return n
    n=resized(5000000)
    if c.measure and c.plan>=(n+1)*usd:
        n=resized(bridge+target)
    new={'target':target,'both':target+bridge,'bridge_only':bridge,'none':0}
    q=F(n,micro)
    debit=q*high
    gross=debit+f+cost(new[c.created])
    if gross>cap or not F(42,100)<=q<=cap or q*usd<F(42,100):
        return 'amount',None
    mark=F(97,100)*q*low
    limit=gross*F(85,100)
    state='possible' if mark-g>limit else 'stop'
    def verify(row):
        assert row['final_raw']==n and row['cost_1e11']==gross*10**11
        assert row['margin_1e13']==(mark-g-limit)*10**13
        factor=F(95,100)*debit
        for key,rule in (
            ('reverse_stop_min_raw',lambda v:v-g>limit),
            ('reverse_95_min_raw',lambda v: v-f-g>=factor)):
            raw=row[key]
            assert rule(F(raw,micro)*low) and not rule(F(raw-1,micro)*low)
        if state=='possible':
            value=F(row['necessary_reverse_raw'],micro)*low
            assert min(mark,value)-g>limit and value-f-g>=factor
            below=value-low/micro
            assert min(mark,below)-g<=limit or below-f-g<factor
        else:
            assert row['necessary_reverse_raw'] is None and mark-g<=limit
    return state,verify

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc=json.loads((ROOT/'Bounds.json').read_bytes())

    def check(self, c, expected=None):
        state,test=reference(c)
        observed=amounts(c)
        self.assertEqual(observed['state'],state,c)
        if expected:self.assertEqual(expected,observed)
        if test: test(observed)
        return state

    def test_all_at_sixty(self):
        seen=set()
        for v in self.doc['examples']:
            c=Case(**v['example'])
            self.check(c,v['result'])
            seen.add(c)
        self.assertEqual(len(seen),144)
        self.assertEqual(trial.fixture_check(),114)

    def test_transitions(self):
        groups=set()
        for g in self.doc['grid']:
            args=tuple(g[i] for i in ('rate','plan','width','created','fee'))
            self.assertNotIn(args,groups)
            groups.add(args)
            xs=g['changes']
            self.assertEqual(xs[0],[100,'possible'])
            self.assertEqual(xs[-1][1],'preliminary')
            n=0
            for (a,state),(end,_) in zip(xs,xs[1:]+[[11001,'end']]):
                self.assertLess(a,end)
                if state=='possible': n+=end-a
                for i in sorted({a,(a+end-1)//2,end-1}):
                    self.assertEqual(self.check(Case(i,*args)),state)
            self.assertEqual(n,g['possible'])
        self.assertEqual(len(groups),216)
        self.assertEqual(len(groups)*10901,self.doc['cent_checks'])

    def test_equal_stop_is_failure(self):
        base=lambda width: amounts(Case(6000,10000,820000,width,'both'))
        self.assertEqual(base(165)['above_mark_1e13'],7*10**12)
        self.assertEqual(base(165)['necessary_reverse_raw'],700001)
        self.assertEqual(base(170)['necessary_reverse_raw'],700000)
        self.assertLess(base(170)['above_mark_1e13'],7*10**12)

    def test_initial_reserve(self):
        for fee in trial.FEES:
            self.assertEqual(self.check(Case(7920,10000,620000,170,'none',fee)),'possible')
            self.assertEqual(self.check(Case(7921,10000,620000,170,'none',fee)),'preliminary')
        self.assertEqual(self.check(Case(10528,10000,620000,165,'none')),'preliminary')

    def test_bad_cases(self):
        for k,v in [('price',0),('price',True),('measure',1),('plan',420000.0),('rate',1),
                    ('width',171),('created','reuse'),('fee',50001)]:
            d=dict(price=6000,rate=10000,plan=420000,width=165,created='target')
            d[k]=v
            with self.assertRaises((ValueError,TypeError)): amounts(Case(**d))

    def test_pins(self):
        for file in [ROOT/'Plan.md',ROOT/'limits.py',trial.SOURCE/'Main.csv',trial.SOURCE/'Bridge-only.csv']:
            self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(),self.doc['pins'][file.name])

if __name__=='__main__':
    assert __debug__
    unittest.main()
