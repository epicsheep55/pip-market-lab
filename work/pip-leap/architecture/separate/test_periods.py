import unittest
from copy import deepcopy
from capture import *
from rules import test as verdict
W,C=dependencies()

def token(team,t,sym,yes,amount=1,minimum=5):
    votes=[{'agent':a,'vote':'YES' if i<yes else 'NO'} for i,a in enumerate(C.ROLES)]
    return dict(base=sym,quote='USDT',symbol=sym+'USDT',team=team,at=t,valid_until=t+120,
        bid=amount*.999,ask=amount,volume=500,min_order=minimum,passed=yes>=10,yes=yes,vetoes=[],waiting=0,votes=votes)

def fake(i,rate=1.006):
    seq=[]
    for j in range(4):
        a,b=allowed(i,j)
        t=b-12 if j==0 else b-48
        obs=t-3
        teams=[]
        for team in (*TEAMS,'other','stable'):
            rows=[]
            if team=='majors':
                rows=[token(team,obs,'ABC',10,[1,.99,.991,rate][j]),
                      token(team,obs,'DEF',9,1)]
            teams.append(dict(key=team,count=len(rows),rows=rows,rounds=j+1,tracking=team not in TEAMS,faults=0))
        p=dict(started=FIRST-1250,cycle=j+1,as_of=obs,ticket=.82,deduction=.002,coins=2,research=True,trading=False,saved=True,state='ready',fresh_for=120,teams=teams)
        c=dict(checked_at=t-1,workers_online=12,workers_with_recent_ballots=12,guardian_fresh=True,
            supervisor_fresh=True,healthy=True,mode='watch-only')
        seq.append(dict(i=i,j=j,checked=t-.5,sent=t,received=t+.5,state='ready',health=c,seal='s',packet=p,digest=sha(enc(p))))
    return seq
def group(obj,k=0):return obj['packet']['teams'][k]
def item(obj,n=0):return group(obj)['rows'][n]
def rec(x):return as_record(C,x[0]['i'],x)

class WindowTest(unittest.TestCase):
    def setUp(self):self.p=fake(1)
    def test_book(self):
        for i in range(4):
            for j,x in enumerate(fake(i)):
                validate(x,i,j,x['received'],'s',W,C)
                prepare(x['packet'])
    def test_edges(self):
        for i in range(4):
            for j in range(4):
                a,b=allowed(i,j)
                for v,flag in [(a,True),(b,True),(a-.0005,False),(b+.0005,False)]:
                    self.assertEqual(valid_time(i,j,v),flag)
    def test_overlap(self):
        item(self.p[0])['at']=allowed(0,3)[1]
        item(self.p[0])['valid_until']=cutoff(1)
        self.assertEqual(rec(self.p)['status'],'invalid')
    def test_restarted(self):
        self.p[2]['packet']['started']+=1
        self.assertEqual(rec(self.p)['status'],'restart')
    def test_cycle(self):
        z=self.p[2]['packet'];z['cycle']=2
        for t in z['teams']:t['rounds']=2
        self.assertEqual(rec(self.p)['status'],'repeated')
    def test_late(self):
        self.p[1]['received']=allowed(1,1)[1]+.1
        with self.assertRaises(ValueError):validate(self.p[1],1,1,FIRST+20000,'s',W,C)
    def test_early_quote(self):
        for j in [1,2,3]:
            packet=deepcopy(self.p)
            item(packet[j])['at']=allowed(1,j)[0]-1
            item(packet[j])['valid_until']=item(packet[j])['at']+120
            self.assertEqual(rec(packet)['status'],'unpriced')
    def test_off(self):
        for m in [dict(mode='active'),dict(healthy=False),dict(workers_online=10),dict(supervisor_fresh=False),dict(guardian_fresh=False),dict(workers_with_recent_ballots=11)]:
            x=deepcopy(self.p[0]);x['health'].update(m)
            with self.assertRaises(ValueError):validate(x,1,0,FIRST+20000,'s',W,C)
    def test_invalid_role(self):
        row=item(self.p[0]);row['votes'][2]['agent']='unknown'
        self.assertEqual(rec(self.p)['status'],'invalid')
    def test_veto(self):
        row=item(self.p[0]);row['votes'][0]['vote']='NO';row['votes'][11]['vote']='YES'
        row['passed']=False;row['vetoes']=['MARKET_RISK']
        self.assertEqual(rec(self.p)['status'],'empty')
    def test_changed_votes(self):
        item(self.p[3])['votes']=[]
        self.assertEqual(rec(self.p)['status'],'matched')
    def test_tie(self):
        group(self.p[0])['rows'][1]=token('majors',item(self.p[0])['at'],'AAB',10)
        self.assertEqual(rec(self.p)['rows'][0]['choice']['base'],'AAB')
        self.assertEqual(rec(self.p)['status'],'unpriced')
    def test_bad_peer(self):
        group(self.p[3])['rows'].pop()
        group(self.p[3])['count']=1
        x=rec(self.p)
        self.assertEqual(x['status'],'matched')
        self.assertIsNone(basket(x,20)['relative'])
    def test_peer_early_not_needed(self):
        group(self.p[1])['rows'].pop()
        group(self.p[1])['count']=1
        self.assertGreater(basket(rec(self.p),20)['relative'],0)
    def test_wrong_unit(self):
        x=item(self.p[3]);x['quote']='USDC';x['symbol']='ABCUSDC'
        self.assertEqual(rec(self.p)['status'],'unpriced')
    def test_quantity(self):
        for q,txt in [(.82,'fits'),(.820001,'too_high'),(1,'too_high'),(None,'unknown')]:
            item(self.p[0])['min_order']=q
            self.assertEqual(rec(self.p)['rows'][0]['choice']['floor'],txt)
    def test_no_early_removed(self):
        self.p[1]=dict(state='missing')
        x=rec(self.p)
        self.assertEqual(x['status'],'unavailable')
        self.assertIsNone(basket(x,20))
        self.assertTrue(x['rows'][0]['marks'][2])
    def test_list(self):
        rows=[rec(fake(i,1.03))for i in range(4)]
        x=make(rows)
        self.assertEqual(x['picks'],4)
        self.assertEqual(x['results'][0]['timing'],'met')
        self.assertEqual(x['results'][0]['ranking'],'met')
        self.assertEqual(x['results'][0]['less_best'],x['results'][0]['mean']['long'])
    def test_peer_different(self):
        x=basket(rec(self.p),20)
        self.assertEqual(2*x['relative'],x['long']-percent(1,.999,20))
    def test_failure(self):
        self.assertEqual(verdict([1,1,1,0]),'failed')
        self.assertEqual(verdict([1,1,1,None]),'unresolved')
        self.assertEqual(verdict([1,None,None,-1]),'failed')
        self.assertEqual(verdict([1,2,3]),'unresolved')
    def test_empty(self):
        p=fake(0)
        p[0]=dict(i=0,state='missing')
        x=make([rec(p)])
        self.assertEqual(x['results'][0]['n'],0)
        self.assertEqual(x['statuses'],{'invalid':1})
    def test_percent(self):
        self.assertEqual(percent(100,100,20),Q(-1,5))
        self.assertEqual(percent(100,101,0),Q(1))
        self.assertEqual(percent(100,101,50),Q('0.495'))
if __name__=='__main__':unittest.main()
