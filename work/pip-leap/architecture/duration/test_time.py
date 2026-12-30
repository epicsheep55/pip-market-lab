"""Synthetic controls and arithmetic checks for the three-horizon comparison."""
from compare_time import *
from copy import deepcopy
from unittest import TestCase,main
def stub(i,k,state='selected',missing=None,ask='100',bids=('98','104','102'),quote='USDC'):
    team=TEAMS[k];s=team.upper()+str(k)
    live=state=='selected'
    symbol=s+quote
    ident=dict(base=s,quote=quote,team=team,symbol=symbol)
    leader=ident|dict(ask=ask,bid=str(int(ask)-1),time=str(tag(i)-15),yes=10+k%3,
        volume='1000000',minimum='5',min_status='too_high') if live else None
    obs=[]
    for j,lag in enumerate(LAGS):
        n=i+lag
        item=dict(start=n+1,index=n,period=REQUESTS[j],time=None,bid=None)
        if not live:item['state']='not_selected'
        elif j==missing:item.update(state='no_current_match',exclusions={'age':1})
        else:item.update(**ident,state='priced',bid=bids[j],time=str(tag(n)+1010))
        obs.append(item)
    return dict(index=i,start=i+1,team=team,state=state,cutoff=tag(i),leader=leader,
             observations=obs,available=int(live),passing=int(live),exclusions={'team_error':1}if state=='invalid'else {})
def document(*cases):
    custom={(r['index'],r['team']):r for r in cases}
    rows=[custom.get((i,t))or stub(i,k,'empty') for i in STARTS for k,t in enumerate(TEAMS)]
    return dict(method=PIN,kind='synthetic',rows=rows,receipts={})
def example():
    return document(stub(18,0),stub(18,1,bids=('105','105','99'),quote='USDT'),
        stub(23,8,missing=1),stub(23,6),stub(30,3),stub(42,7,'invalid'),stub(42,6),stub(48,1))

class Core(TestCase):
    def test_schedule(self):
        s=plan()
        self.assertEqual(len(STARTS),31)
        self.assertEqual(label(tag(18)),'2026-12-27 03:00:00')
        self.assertEqual(label(tag(48)),'2026-12-27 13:00:00')
        self.assertEqual(tag(48)+WINDOWS[2][1],tag(59)+1080)
        self.assertEqual((tag(30)-tag(18),tag(42)-tag(30)),(14400,14400))
        self.assertEqual(s['offsets'],[0,2,11])
    def test_empty(self):
        c=evaluate(document())
        self.assertEqual(c['sets']['starts'],{'empty':31})
        for q in c['results']:
            self.assertIsNone(q['summary']['change']);self.assertIsNone(q['most_favorable'])
            self.assertEqual(q['matched_leaders'],0)

    def test_unbalanced(self):
        c=evaluate(example())
        self.assertEqual(c['sets']['starts'],dict(matched=3,unpriced=1,invalid=1,empty=26))
        self.assertEqual(c['sets']['teams'],dict(selected=7,invalid=1,empty=271))
        self.assertEqual(c['sets']['minima'],dict(too_high=7))
        for q in c['results']:
            factor=Q(10000-q['allowance_bps'],10000)
            self.assertEqual(q['summary']['change'],Q(7,3)*factor)
            self.assertEqual(q['summary']['early'],Q(595,6)*factor-100)
            self.assertEqual(q['disjoint']['change'],Q(3,2)*factor)
            self.assertEqual(q['most_favorable'],31)
            self.assertEqual(q['without']['change'],Q(3,2)*factor)
            self.assertEqual(q['transitions']['negative_positive'],3)
            self.assertEqual(q['transitions']['positive_negative'],1)
            self.assertEqual(q['matched_leaders'],4)

    def test_timing(self):
        for j,(lo,hi) in enumerate(WINDOWS):
            for delta in (lo-1,lo,hi,hi+1):
                r=stub(18,0)
                r['observations'][j]['time']=str(tag(18)+delta)
                if lo<=delta<=hi:self.assertTrue(check_record(r))
                else:
                    with self.assertRaises(ValueError):check_record(r)
    def test_rejects(self):
        for edit in [dict(bid='0'),dict(quote='USDT'),dict(start=21),dict(index=5),dict(state='ambiguous')]:
            r=stub(18,0)
            r['observations'][2].update(edit)
            with self.assertRaises(ValueError):check_record(r)
        for edit in [dict(bid='111'),dict(ask='99'),dict(yes=True),dict(yes=9),dict(symbol='BB'),
                     dict(time=str(tag(18)+1)),dict(min_status='possible')]:
            r=stub(18,0)
            r['leader'].update(edit)
            with self.assertRaises(ValueError):check_record(r)
        doc=example()
        for miss in (doc['rows'][1:],doc['rows']+[doc['rows'][0]],doc['rows'][1:]+doc['rows'][1:2]):
            with self.assertRaises(ValueError):evaluate(doc|dict(rows=miss))
    def test_equal(self):
        x=evaluate(document(stub(18,0,bids=('100','102','100'))))
        for i,z in enumerate(x['results']):
            self.assertEqual(z['summary']['change'],0)
            self.assertEqual(z['summary']['early'],[Q(-1,5),0,Q(-1,2)][i])
            self.assertIsNone(z['without']['change'])
            self.assertEqual(z['transitions']['flat_flat'],int(i==1))
    def test_repeat(self):
        a=example()
        b=deepcopy(a);b['rows'].reverse()
        self.assertEqual(evaluate(a),evaluate(b))
        self.assertEqual(a,example())

def ballot(c,s,when,n=10,vs=5000,quote='USDT'):
    v=[{'agent':r,'vote':'YES' if j<n else 'NO'}for j,r in enumerate(c.ROLES)]
    return dict(symbol=s+quote,base=s,quote=quote,team=TEAMS[0],volume=vs,bid=99,ask=100,at=when,valid_until=when+120,
        yes=n,waiting=0,min_order=.8,passed=n>=10,votes=v,vetoes=[])
def batch(when,*rows):
    return dict(state='ready',packet=dict(as_of=when,cycle=4,teams=[dict(key=TEAMS[0],rounds=4,
                faults=0,count=len(rows),rows=list(rows))]),received=when+1)

class Feed(TestCase):
    def test_base(self):
        c=original()
        i=18;t=tag(i)-15
        lines=[ballot(c,name,t,n,v) for name,n,v in [('A',10,15),('B',11,8),('C',11,9),('D',11,9)]]
        lead=choose(c,i,TEAMS[0],batch(t,*lines))['leader']
        self.assertEqual(lead['base'],'C')
        self.assertEqual(lead['min_status'],'possible')
        for j,lag in enumerate(LAGS):
            m=tag(i+lag)+1010
            def lookup(*rows):return later(c,i,j,TEAMS[0],batch(m,*rows),lead)
            self.assertEqual(lookup(ballot(c,'C',m,8))['state'],'priced')
            self.assertEqual(lookup(ballot(c,'C',m,quote='USDC'))['state'],'no_current_match')
            self.assertEqual(lookup(ballot(c,'C',m),ballot(c,'C',m))['state'],'ambiguous')
            self.assertEqual(lookup(ballot(c,'C',m-180))['state'],'no_current_match')

    def test_empty_vs_invalid(self):
        c=original();t=tag(18)-15
        op=lambda o:choose(c,18,TEAMS[0],o)['state']
        self.assertEqual(op(batch(t,ballot(c,'X',t,9))),'empty')
        self.assertEqual(op(batch(t,ballot(c,'X',t),ballot(c,'X',t))),'invalid')
        self.assertEqual(op(batch(t,ballot(c,'X',t,10)|dict(waiting=2))),'invalid')
        self.assertEqual(op(dict(state='missing')),'invalid')

if __name__=='__main__':main()
