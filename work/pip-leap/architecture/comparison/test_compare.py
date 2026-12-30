import copy,unittest,unittest.mock as mock,tempfile
import sample as sm
from statistics_check import *
TEAM='networks'
T=at(0)
def asset(x,yes=10,v=100,q='USDT',t=T-12,ask=100,bid=99.9):
    return {'team':TEAM,'base':x,'symbol':x+q,'quote':q,'volume':v,'at':t,'valid_until':t+120,
            'yes':yes,'waiting':0,'passed':yes>=10,'bid':bid,'ask':ask,'min_order':5,'vetoes':[],
            'votes':[{'agent':role,'vote':'YES'if n<yes else'NO'}for n,role in enumerate(ROLES)]}
def obj(rows,now=T-9):
    return dict(state='ready',received=now,packet={'as_of':now-1,'cycle':20,'teams':[
        dict(key=TEAM,rows=rows,count=len(rows),rounds=20,faults=0)]})
def lookup(rows):
    return {arm:(focal,controls)for arm,focal,controls in choices(0,TEAM,{r['symbol']:r for r in rows})}
def testmark(x,bid=100,t=T+971):return asset(x,10,t=t,ask=bid+1,bid=bid)
def perf(i,net=0,coin='A',arm='cash'):
    return dict(slot=i,comparison=arm,status='priced',asset=coin,net=net,gross=net,stress=net,drift=net,self_draw=False,
       entry_gate='too_high',resale_gate='too_high')
class Boundaries(unittest.TestCase):
    def test_origin(self):
        self.assertEqual(stamp(T),'2026-12-26 21:00:00')
        self.assertEqual(stamp(at(59)+1080),'2026-12-27 16:58:00')
    def test_edges(self):
        for offset in (-20,-1,0):self.assertTrue(in_window(T+offset,T,'before'))
        for offset in (-21,.0001,180):self.assertFalse(in_window(T+offset,T,'before'))
        for offset in (900,1080):self.assertTrue(in_window(T+offset,T,'later'))
        for offset in (-100,899,1081):self.assertFalse(in_window(T+offset,T,'later'))
    def test_cutoff(self):
        a=asset('X',t=T-120)
        self.assertEqual(len(candidates(obj([a]),TEAM,T)[0]),1)
        a['valid_until']-=.01
        self.assertFalse(candidates(obj([a]),TEAM,T)[0])
    def test_veto(self):
        a=asset('X');a['votes'][0]['vote']='NO';a['votes'][-1]['vote']='YES'
        a.update(vetoes=['MARKET_RISK'],passed=False)
        self.assertEqual(panel(a),'veto')
        a['passed']=True
        with self.assertRaises(ValueError):panel(a)
    def test_wait(self):
        a=asset('X');a['votes'][-1]['vote']='WAIT';a.update(waiting=1,passed=False)
        self.assertEqual(panel(a),'pending')
    def test_unique(self):
        a=asset('X');a['votes'][-1]=a['votes'][0]
        with self.assertRaises(ValueError):panel(a)
    def test_duplicate_prices(self):
        c=candidates(obj([asset('X'),asset('X',9)]),TEAM,T)
        self.assertEqual(c,({},dict(ambiguous=1)))
    def test_outage(self):
        a=obj([asset('X')]);a['packet']['teams'][0]['faults']=1
        self.assertFalse(candidates(a,TEAM,T)[0])
    def test_later(self):
        m=testmark('X',t=T+900)
        self.assertTrue(candidates(obj([m],T+1018),TEAM,T,True)[0])
        m['at']-=1;m['valid_until']-=1
        self.assertFalse(candidates(obj([m],T+1018),TEAM,T,True)[0])
    def test_early(self):
        for stage in TYPES:
            with mock.patch('sample.time.time',return_value=0),mock.patch('sample.readlocal')as readnow:
                self.assertEqual(capture(0,stage,'mock')['cause'],'missed_window')
                readnow.assert_not_called()
    def test_hard_limits(self):
        with self.assertRaises(ValueError):file(-1,'before')
        with self.assertRaises(ValueError):file(60,'later')
        with self.assertRaises(ValueError):uns(b'{"x":3,"x":1}')
        with self.assertRaises(ValueError):uns(b'{"x":NaN}')
    def test_late_receipt(self):
        with mock.patch('sample.time.time',return_value=T-1),mock.patch('sample.readlocal',return_value=(T-1,T+1,{})):
            self.assertEqual(capture(0,'before','mock')['cause'],'outside_window')
    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory()as d:
            q=Path(d).resolve()/'toy.txt'
            write(q,b'a')
            with self.assertRaises(ValueError):write(q,b'b')
            self.assertEqual(q.read_bytes(),b'a')
class Matched(unittest.TestCase):
    def setUp(self):
        self.x=asset('X',10,105)
        self.y=asset('Y',9,1500)
        self.z=asset('Z',9,110)
        self.a=asset('A',12,75)
    def test_exact(self):
        v=lookup([self.a,self.x,self.y,self.z])
        self.assertEqual(v['10vs9'],(self.x,[self.y]));self.assertEqual(v['10vs9Nearest'],(self.x,[self.z]))
        self.assertEqual(v['12vs9'],(self.a,[self.y]))
        self.assertEqual(v['cash'][0],self.a)
        self.assertEqual(len(v['multiRank'][1]),2)
    def test_quote(self):
        v=lookup([self.x,asset('Y',9,q='USDC')])
        self.assertIsNone(v['10vs9'][1])
        self.assertEqual(v['random'][1],[self.x])
        self.assertNotIn('multiRank',v)
    def test_random(self):
        self.assertEqual(lookup([self.x,self.y])['random'],lookup([self.y,self.x])['random'])
    def test_no_redraw(self):
        v=lookup([self.x,self.y,self.z])
        marks={a+'USDT':testmark(a)for a in ('X','Z')}
        row=compare(0,TEAM,'10vs9',*v['10vs9'],marks)
        self.assertEqual(row['status'],'missing_peer')
        self.assertIsNone(row['net'])
        self.assertEqual(row['peers'],'YUSDT')
    def test_haircut(self):
        t=outcome(self.x,testmark('X',100))
        self.assertEqual(t['net'],D('-.2'));self.assertEqual(t['stress'],D('-.5'));self.assertEqual(t['gross'],0)
    def test_bid_ask(self):
        y=compare(0,TEAM,'10vs9',self.x,[self.y],{'XUSDT':testmark('X',101),'YUSDT':testmark('Y',99)})
        self.assertEqual(y['net'],1.996)
        self.assertEqual(y['gross'],2)
        self.assertEqual(y['status'],'priced')
    def test_resale(self):
        row=asset('X')
        row['min_order']=.82
        self.assertEqual(gates(row),('possible','too_high'))
        row['min_order']=None
        self.assertEqual(gates(row),('unknown','unknown'))
        row['min_order']=.695606
        self.assertEqual(gates(row),('possible','possible'))
    def test_rotated(self):
        obs=compare(0,TEAM,'cash',self.x,[],{'XUSDC':testmark('X')})
        self.assertIsNone(obs['net'])
    def test_tie(self):
        self.assertEqual(lookup([asset('Z'),asset('Q')])['10vs9'][0]['base'],'Q')
    def test_self(self):
        obs=compare(0,TEAM,'random',self.x,[self.x],{'XUSDT':testmark('X',99)})
        self.assertEqual(obs['net'],0);self.assertTrue(obs['self_draw'])
    def test_missing_whole_set(self):
        row=compare(0,TEAM,'rank',self.x,[self.x,self.a],{'XUSDT':testmark('X',101)})
        self.assertIsNone(row['net']);self.assertIsNone(row['reference_net'])
    def test_weights(self):
        data=[perf(0,3,'X'),perf(0,5,'Y'),perf(1,-2)]
        s=assess('cash',data,60)
        self.assertEqual(s['net'],1)
        self.assertIsNone(s['wave3'])
        self.assertEqual(s['drop_best'],-2)
        self.assertEqual(s['empty'],58)
    def test_intervals(self):
        self.assertIsNone(interval({i:1 for i in range(19)},60,3,20))
        self.assertIsNone(interval({i:1 for i in range(50)},60,3,9))
        z=interval({i:2 for i in range(60)},60,3,12)
        self.assertEqual(z,dict(low=2,high=2,valid=10000))
    def test_no_data(self):
        self.assertIsNone(assess('cash',[],60)['net'])
        self.assertEqual(assess('cash',[],60)['empty'],60)
    def test_previous_samples(self):
        root=BASE.parents[2]/'pip-market-qa'
        p=uns((root/'sample-14.json').read_bytes())
        header(p,p['as_of']+1)
        ob=dict(state='ready',received=p['as_of']+1,packet=p)
        accepted=sum(len(candidates(ob,k,p['as_of']+10)[0])for k in TEAMS)
        self.assertGreater(accepted,10)
        p['trading']=True
        with self.assertRaises(ValueError):header(p,p['as_of']+1)
if __name__=='__main__':unittest.main()
