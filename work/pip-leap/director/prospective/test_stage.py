"""Synthetic compressed packets. No market data, service, clock or study files."""
import csv,io,gzip
from copy import deepcopy
from unittest import TestCase,main
from rebuild import TEAMS,ROLES,cut,canonical,digest,inspect_slot,envelope,parse
from aggregate import summarize,interval,compare_stats
from verify_stage import csvcheck,rebuild
S='fixture'
def sign(o):
    if o['state']=='ready':
        p=o['packet']
        for g in p['teams']:g['count']=len(g['rows'])
        p['coins']=sum(x['count']for x in p['teams'])
        o['checksum']=digest(canonical(p))
    return o
def data(o):return o['packet']['teams'][0]['rows']
def fake(i,k,gap=False,wave=False):
    t=cut(i)
    old=k=='before'
    x=dict(number=i,stage=k,cutoff=t,seal=S)
    if gap:return dict(x,state='missing',cause='simulated absence')
    now=t+(-10 if old else 1020)
    groups=[dict(key=key,rows=[],faults=[],rounds=1) for key in TEAMS+['other','stable']]
    packet=dict(teams=groups,research=True,trading=False,saved=True,state='ready',cycle=1,as_of=now,fresh_for=120)
    configs=[('A',10,100,101),('B',9,125,100),('C',9,80,98),('D',12,200,110),('E',11,91,90),('F',8,40,100)]
    for a,n,v,mark in (configs[:2] if wave else configs):
        base=a+str(i%18)
        if wave:
            bid=99.99+(0 if old or a!='A' else 1 if i%4<2 else -1)
            ask=round(bid+.02,6)
        else:bid,ask=(99,100) if old else (mark,mark+1)
        choices=[dict(agent=role,vote='YES' if j<n else 'NO') for j,role in enumerate(ROLES)]
        groups[0]['rows'].append(dict(base=base,symbol=base+'USDT',quote='USDT',team=TEAMS[0],
            at=now-1,valid_until=now+119,volume=v,yes=n,waiting=0,passed=n>=10,
            min_order=.695606,bid=bid,ask=ask,votes=choices,vetoes=[]))
    return sign(dict(x,started=now-1,sent=now-1,received=now,packet=packet,state='ready'))

def run(n,omit=False,gaps=(),all_missing=False):
    calls=[]
    def loader(i,k):
        calls.append((i,k))
        p=fake(i,k,all_missing or (i,k) in gaps,True)
        if omit and k=='later' and i%4>=2:data(p).pop(1)
        return gzip.compress(canonical(sign(p)),mtime=0)
    output=rebuild(n,loader,S)
    assert calls==[(i,k) for i in range(n)for k in ('before','later')]
    return output
class Raw(TestCase):
    def setUp(self):
        self.a=fake(0,'before')
        self.b=fake(0,'later')
    def rows(self):
        arms,_,_=inspect_slot(0,sign(self.a),lambda:sign(self.b),S)
        return {r['comparison']:r for r in arms}
    def test_primary(self):
        r=self.rows()
        self.assertEqual(len(r),12)
        self.assertEqual(r['10vs9']['asset'],'A0USDT')
        self.assertEqual(r['10vs9']['peers'],'B0USDT')
        self.assertEqual(r['10vs9Nearest']['peers'],'B0USDT')
        self.assertEqual(r['10vs9']['net'],.998)
        self.assertEqual(r['cash']['asset'],'D0USDT')
        self.assertEqual(r['cash']['net'],9.78)
        self.assertAlmostEqual(r['rank']['net'],.998*(110-(110+90+101)/3))
        data(self.a)[1]['volume']=126
        self.assertEqual(self.rows()['10vs9Nearest']['peers'],'C0USDT')
        self.assertEqual(self.rows()['10vs9']['peers'],'B0USDT')
    def test_order_and_legs(self):
        old=self.rows()
        data(self.a).reverse()
        data(self.b).reverse()
        self.assertEqual(old,self.rows())
        for r in old.values():
            self.assertAlmostEqual(r['net'],r['drift']-r['spread']-r['fee'])
            self.assertAlmostEqual(r['net'],r['focal_net']-r['reference_net'])
    def test_exact_time(self):
        d=data(self.a)[0]
        d.update(at=cut(0)-120,valid_until=cut(0))
        self.assertIn('10vs9',self.rows())
        d['valid_until']-=1
        self.assertNotIn('10vs9',self.rows())
    def test_later_time(self):
        d=data(self.b)[1]
        d.update(at=cut(0)+900,valid_until=cut(0)+1020)
        self.assertEqual(self.rows()['10vs9']['status'],'priced')
        d['at']-=1
        d['valid_until']-=1
        self.assertEqual(self.rows()['10vs9']['status'],'missing_peer')
        self.assertTrue(self.rows()['score10']['net'] is not None)
    def test_missing_both(self):
        del data(self.b)[:2]
        self.assertEqual(self.rows()['10vs9']['status'],'missing_both')
        self.assertEqual(self.rows()['10vs9']['net'],None)
    def test_duplicate_roles(self):
        data(self.a)[0]['votes'][1]['agent']=ROLES[0]
        self.assertFalse(self.rows())
    def test_identity(self):
        data(self.b)[0].update(quote='USDC',symbol='A0USDC')
        self.assertEqual(self.rows()['10vs9']['status'],'missing_leader')
        data(self.b).append(deepcopy(data(self.b)[1]))
        self.assertEqual(self.rows()['10vs9']['status'],'missing_both')
    def test_malformed(self):
        for prop in ('bid','ask','volume','min_order'):
            old=data(self.b)[0][prop]
            data(self.b)[0][prop]=True
            self.assertEqual(self.rows()['10vs9']['status'],'missing_both')
            data(self.b)[0][prop]=old
        self.assertRaises(ValueError,parse,'{"a":1,"a":1}')
    def test_minimum(self):
        for floor,entry,sale in [(None,'unknown','unknown'),(.695606,'possible','possible'),(.695607,'possible','too_high'),(.82,'possible','too_high'),(.820001,'too_high','too_high')]:
            data(self.a)[0]['min_order']=floor
            row=self.rows()['10vs9']
            self.assertEqual((row['entry_gate'],row['resale_gate']),(entry,sale))
    def test_seal_header(self):
        for k,v in [('seal','X'),('number',1),('number',False),('checksum','bad'),('received',cut(0)+1)]:
            self.assertRaises(ValueError,envelope,dict(self.a,**{k:v}),0,'before',S)
        self.a['packet']['saved']=False
        self.assertRaises(ValueError,self.rows)
    def test_quote_changed(self):
        for r in data(self.a):
            if r['yes']==9:r.update(quote='USDC',symbol=r['base']+'USDC')
        row=self.rows()['10vs9']
        self.assertEqual(row['status'],'no_peer')
        self.assertIsNone(row['reference_net'])
        self.assertIsNone(row['net'])
    def test_no_lookahead(self):
        def mutate_after_freeze():
            data(self.a)[0]['ask']=999
            return self.b
        pair,_,_=inspect_slot(0,self.a,mutate_after_freeze,S)
        self.assertEqual(next(q for q in pair if q['comparison']=='10vs9')['net'],.998)
    def test_aggregate_same_error_legs(self):
        row=self.rows()['10vs9']
        keys=[k for k in row if k not in ('base','spread','fee')]
        row['cutoff']='synthetic'
        keys.append('cutoff')
        altered=deepcopy(row)
        altered['focal_net']+=1
        altered['reference_net']+=1
        buf=io.StringIO()
        w=csv.DictWriter(buf,keys,extrasaction='ignore')
        w.writeheader()
        w.writerow(altered)
        issues=csvcheck([row],buf.getvalue())
        self.assertEqual({i[-1] for i in issues},{'focal_net','reference_net'})

class Stage(TestCase):
    def test_prefix(self):
        for n in (1,2,3,17,29,30,31,59):
            x=run(n)
            self.assertEqual(len(x['status']),n*9)
            self.assertEqual(len(x['files']),n*2)
            m=x['summary']['compared'][0]
            self.assertEqual(m['starts'],n)
            self.assertEqual(m['empty'],0)
            self.assertIsNone(m['wave3'])
            if n<=30:self.assertIsNone(m['second'])
    def test_mature_gaps(self):
        r=run(3,gaps=[(0,'before'),(1,'later')])
        q=r['summary']['compared'][0]
        self.assertEqual((q['selected'],q['paired'],q['empty']),(2,1,2))
        self.assertEqual(q['missing'],{'missing_both':1})
    def test_empty(self):
        r=run(60,all_missing=True)
        for m in r['summary']['compared']:
            self.assertEqual(m['empty'],60)
            self.assertIsNone(m['net'])
            self.assertIsNone(m['wave3'])
    def test_missingness(self):
        x=run(60,True)['summary']
        z=x['compared'][0]
        self.assertEqual((z['starts'],z['assets'],z['empty']),(30,18,30))
        self.assertAlmostEqual(z['net'],.997900209979)
        for k in ('wave3','wave6'):
            self.assertGreaterEqual(z[k]['valid'],9900)
            self.assertEqual(z[k]['low'],z[k]['high'])
        self.assertEqual(x['diagnostics']['10vs9']['missing']['weight'],.5)
        y=deepcopy(x)
        y['compared'][0]['net']+=1
        self.assertEqual(compare_stats(x,y),['10vs9/net'])
    def test_distribution(self):
        self.assertIsNone(interval([0]*19+[None]*41,3,10))
        self.assertIsNone(interval([0]*60,6,9))
        self.assertEqual(interval([1,-1]*30,6,10),dict(low=0.,high=0.,valid=10000))
        self.assertEqual(interval([1]*60,3,10),dict(low=1.,high=1.,valid=10000))
    def test_bad_prefix(self):
        for n in [0,61,-10,False]:self.assertRaises(ValueError,run,n)
if __name__=='__main__':main()
