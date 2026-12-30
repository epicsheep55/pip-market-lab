import unittest
import copy
from rule import *
from sample_one import check_before_read,watch,subset,put,sha,b,get
from settle import transport,verified_record
from pathlib import Path
from tempfile import TemporaryDirectory

def fixture(i):
    a=scheduled(i)+2
    rows={}
    for name in COINS:
        mid=100
        if name in ('BNB','RAY') and i%4==1:mid=105
        if name in ('BNB','RAY') and i%4==3:mid=104
        r=dict(symbol=name+'USDT',base=name,quote='USDT',team=MAP[name],at=a-1,valid_until=a+119,
            bid=mid-.02,ask=mid+.02,bid_size=19,ask_size=15,yes=12,waiting=0,passed=True,min_order=5,vetoes=[])
        r['votes']=[dict(agent=k,vote='YES')for k in ROLES]
        rows[name]=[r]
    return dict(index=i,scheduled=scheduled(i),received=a+1,sent=a,state='ready',as_of=a,started=ORIGIN-90,cycle=i+1,
                health=dict(checked_at=a-1,healthy=True,guardian_fresh=True,supervisor_fresh=True,workers_online=12,workers_with_recent_ballots=12,mode='watch-only'),
                rows=rows,seal='f'*64,packet_sha256='a'*64,checked=a-.08)
def mark(r,k,v):
    for a in r['votes']:
        if a['agent']==k:a['vote']=v
    r['yes']=sum(z['vote']=='YES' for z in r['votes'])
    r['waiting']=sum(z['vote']=='WAIT'for z in r['votes'])
    r['vetoes']=[z['agent']for z in r['votes']if z['agent']in ROLES[:2] and z['vote']!='YES']
    r['passed']=r['yes']>=10 and not r['vetoes']and not r['waiting']
def row(q,j,k):return q[j]['rows'][k][0]
class Test(unittest.TestCase):
    def setUp(self):self.q={i:fixture(i)for i in range(4)}
    def runstudy(self):return study(self.q,1)
    def runone(self):return self.runstudy()['rows']['majors'][0]
    def test_time(self):
        self.assertEqual(scheduled(47),int(datetime(2026,12,28,12,20,tzinfo=timezone.utc).timestamp()))
        self.assertEqual(set(scheduled(i)-scheduled(i-1)for i in range(1,48)),{1200,2400})
        for i in (-1,.5,True,48):self.assertRaises(ValueError,scheduled,i)
    def test_prices(self):
        x=self.runone()
        r=x['cases']['20']
        self.assertEqual(x['chosen'],'BNB')
        self.assertEqual(x['signal'],F(1,20))
        self.assertEqual(x['mid'],F(1,25))
        self.assertEqual(x['delayed'],F(-1,21))
        self.assertEqual(r['leader'],F(10398,10002)*F(998,1000)-1)
        self.assertEqual(r['equal'],(r['leader']+4*(F(9998,10002)*F(998,1000)-1))/5)
        self.assertFalse(x['necessary'])
        self.assertEqual(x['gates'],dict(ask_quantity=True,bid_quantity=True,decision_flag=True,entry_flag=True,entry_min=False,sale_min=False))
        self.assertEqual(x['cases']['0']['leader']+1,F(10398,10002))
        self.assertEqual(x['cases']['50']['leader']+1,F(10398,10002)*F(995,1000))
    def test_missing_minimum(self):
        for i in [2,3]:row(self.q,i,'BNB')['min_order']=None
        self.assertTrue(self.runone()['supported'])
        self.assertIsNone(self.runone()['gates']['entry_min'])
        self.assertFalse(self.runone()['necessary'])
    def test_depth(self):
        for i in [2,3]:row(self.q,i,'BNB')['min_order']=.82
        self.assertTrue(self.runone()['necessary'])
        row(self.q,3,'BNB')['bid_size']=.0075
        self.assertFalse(self.runone()['gates']['bid_quantity'])
        row(self.q,2,'BNB')['ask_size']=.007
        self.assertFalse(self.runone()['gates']['ask_quantity'])
    def test_tie(self):
        row(self.q,1,'BNB').update(bid=99.98,ask=100.02)
        self.assertEqual(self.runone()['chosen'],'BNB')
        mark(row(self.q,1,'BNB'),'LIQUIDITY_DATA','NO')
        self.assertEqual(self.runone()['chosen'],'BTC')
        self.assertNotIn('BNB',self.runone()['eligible'])
    def test_vote(self):
        r=row(self.q,1,'BNB')
        for k in ROLES[2:4]:mark(r,k,'NO')
        self.assertTrue(self.runone()['durable'])
        mark(r,ROLES[4],'NO')
        self.assertTrue(self.runone()['supported'])
        self.assertFalse(self.runone()['durable'])
        self.assertFalse(self.runone()['necessary'])
        mark(r,ROLES[5],'WAIT')
        self.assertEqual(self.runone()['chosen'],'BTC')
        mark(r,ROLES[0],'WAIT')
        self.assertTrue(self.runone()['supported'])
        r['passed']=True
        self.assertEqual(self.runone()['state'],'missing')
    def test_rows(self):
        for patch in [dict(ask=1),dict(at=ORIGIN-800),dict(at=ORIGIN+100),dict(valid_until=ORIGIN),dict(votes=[]),
                      dict(quote='USDC'),dict(symbol='BNB'),dict(team='foo'),dict(waiting=False),dict(yes=11),
                      dict(vetoes=['MARKET_RISK']),dict(min_order=0),dict(bid=True),dict(ask_size=-1),dict(bid_size=float('nan'))]:
            with self.subTest(patch=patch):
                q=copy.deepcopy(self.q)
                row(q,0,'BTC').update(patch)
                self.assertEqual(at_one(q,0,'majors')['state'],'missing')
                self.assertEqual(at_one(q,0,'related')['state'],'paired')
    def test_dup_role(self):
        r=row(self.q,0,'ETH')
        r['votes'][4]['agent']=r['votes'][5]['agent']
        self.assertTrue(self.runone()['errors'])
    def test_no_lookahead(self):
        mark(row(self.q,2,'BNB'),'MARKET_RISK','NO')
        row(self.q,3,'BNB').update(ask=7,bid=6)
        x=self.runone()
        self.assertEqual(x['chosen'],'BNB')
        self.assertFalse(x['durable'])
        self.assertFalse(x['necessary'])
        self.assertLess(x['cases']['20']['leader'],F(-9,10))
        self.assertTrue(x['supported'])
    def test_missing(self):
        for j in range(4):
            for bad in ('BNB','XRP'):
                q=copy.deepcopy(self.q)
                q[j]['rows'][bad]=[]
                x=at_one(q,0,'majors')
                self.assertEqual(x['chosen'],'BNB'if j>=2 else None)
                self.assertFalse(x['supported'])
                self.assertNotIn('cases',x)
                self.assertTrue(at_one(q,0,'related')['supported'])
                self.assertEqual(study(q,1)['joint'],[])
    def test_duplicate(self):
        self.q[3]['rows']['XRP']*=2
        x=self.runone()
        self.assertEqual(x['state'],'missing')
        self.assertEqual(x['errors'],[(3,'XRP','duplicates')])
    def test_restart(self):
        self.q[2]['started']+=10
        self.assertFalse(self.runone()['supported'])
        self.assertEqual(self.runone()['chosen'],'BNB')
    def test_vacuous(self):
        for coin in GROUPS['majors'][1:]:mark(row(self.q,1,coin),'MARKET_RISK','NO')
        x=self.runone()
        self.assertEqual(x['state'],'single')
        self.assertEqual(x['cases']['20']['gap'],0)
        self.assertEqual(self.runstudy()['summary']['majors']['primary']['n'],0)
        mark(row(self.q,1,'BNB'),'LIQUIDITY_DATA','NO')
        self.assertEqual(self.runone()['state'],'empty')
        self.assertIsNone(self.runone()['chosen'])
    def test_blocks(self):
        q={i:fixture(i)for i in range(48)}
        z=study(q)
        self.assertEqual(z['joint'],list(range(12)))
        self.assertEqual(z['summary']['majors']['criteria'],'met')
        self.assertEqual(z['summary']['majors']['exclude_coin']['BNB']['n'],0)
        self.assertTrue(all(k['n']==10 for k in z['summary']['related']['exclude_block'].values()))
        q.pop(17)
        self.assertEqual(study(q)['summary']['majors']['criteria'],'incomplete')
        for i in (3,7):row(q,i,'BNB').update(ask=11,bid=10)
        self.assertEqual(study(q)['summary']['majors']['criteria'],'failed')
        self.assertEqual(study(q)['summary']['majors']['nonpositive'],[0])
        self.assertEqual(study(q)['summary']['related']['criteria'],'incomplete')
        self.assertEqual(len(study(q)['joint']),11)
        self.assertTrue(b(transport(study(q))))
    def test_intersection(self):
        q={i:fixture(i)for i in range(48)}
        for j in [1,2,3]:q[4*j]['rows']['BTC']=[]
        for j in [4,5,6,7]:q[4*j]['rows']['JUP']=[]
        x=study(q)
        self.assertEqual(x['joint'],[0,8,9,10,11])
        self.assertEqual([z['primary']['n']for z in x['summary'].values()],[9,8])
        self.assertTrue(all(z['joint']['n']==5 for z in x['summary'].values()))
    def test_observer(self):
        x=self.q[0]
        p=dict(cycle=x['cycle'],research=True,saved=True,trading=False,as_of=x['as_of'],started=x['started'],state='ready',
            ticket=.82,deduction=.002,fresh_for=120,teams=[dict(key=MAP[k],count=1,rounds=x['cycle'],faults=0,rows=[v[0]])for k,v in x['rows'].items()])
        p['teams'][0]['rows'][0]['votes'][0]['reason']='do not keep'
        p['teams'][0]['rows'].append(dict(symbol='ABCUSDT'))
        p['teams'][0]['count']=2
        v=subset(p,x['sent'],x['received'],0)
        self.assertNotIn(b'do not keep',b(v))
        self.assertNotIn(b'ABCUSDT',b(v))
        self.assertRaises(ValueError,subset,p,x['sent'],ORIGIN+90,0)
        self.assertEqual(len(v['rows']['BNB'][0]['votes']),12)
        self.assertRaises(ValueError,subset,{**p,'cycle':0},x['sent'],x['received'],0)
        t=p['teams'][1]
        for k,v in (('count',True),('rounds',True),('faults',False)):
            original=t[k];t[k]=v
            self.assertEqual(subset(p,x['sent'],x['received'],0)['rows']['BTC'][0]['team'],'wrong_group')
            t[k]=original
        p['teams'][0]['faults']=1
        w=subset(p,x['sent'],x['received'],0)
        self.assertEqual(w['rows']['BNB'][0]['team'],'wrong_group')
        p['trading']=True
        self.assertRaises(ValueError,subset,p,x['sent'],x['received'],0)
    def test_attestation(self):
        v=self.q[0];a=v['health']
        self.assertEqual(watch(b(a).hex(),v['checked'],0),a)
        for k,w in (('checked_at',ORIGIN-1),('checked_at',ORIGIN+50),('mode','active'),('workers_online',10),('healthy',1),('workers_with_recent_ballots',11),('supervisor_fresh',False)):
            self.assertIsNone(watch(b({**a,k:w}).hex(),v['checked'],0))
        self.assertIsNone(watch(b(a).hex(),v['checked']+16,0))
        self.assertIsNone(watch('skip',v['checked'],0))
        for k,w in (('cycle',True),('received',True),('packet_sha256','z'*64),('index',False),('health',{}),('started',True)):
            self.assertRaises(ValueError,verified_record,0,b({**v,k:w}),v['seal'])
    def test_slow_reader(self):
        v=self.q[0];a=v['health'];t=a['checked_at']
        check_before_read(a,t+1,t+15,t-9)
        for verified,sent,started in [(t+14,t+28,t-9),(t+1,t+15.001,t-9),(t,t-1,t-3),(t,t+2,t+1)]:
            self.assertRaises(ValueError,check_before_read,a,verified,sent,started)
            new={**v,'checked':verified,'sent':sent,'received':sent+1,'started':started}
            self.assertRaises(ValueError,verified_record,0,b(new),v['seal'])
    def test_write(self):
        x=self.q[0]
        with TemporaryDirectory() as tmp:
            dst=Path(tmp).resolve()/'part.json'
            self.assertEqual(put(dst,x),sha(b(x)))
            self.assertEqual(verified_record(0,get(dst),x['seal']),x)
            self.assertRaises(ValueError,verified_record,1,get(dst),x['seal'])
            self.assertRaises(ValueError,verified_record,0,get(dst),'000')
            self.assertRaises(ValueError,put,dst,x)
    def test_gap(self):
        self.assertEqual(study({})['summary']['majors']['criteria'],'incomplete')
        self.assertTrue(all(r['state']=='missing'for r in study({})['rows']['majors']))
        self.assertIsNone(study({})['summary']['related']['primary']['leader'])
if __name__=='__main__':unittest.main()
