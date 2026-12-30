"""Offline checks. Synthetic alerts only."""
from pot import *
from copy import deepcopy
import unittest

def alert(offset=0,team='majors',votes=10,minimum=5,bid=102,ask=100,base=None,lag=901):
    t=protocol()['start']+offset
    return dict(team=team,symbol=(base or team.upper())+'USDT',at=t,yes=votes,ask=ask,bid=bid,
                mark=t+lag if bid else None,minimum=minimum,state='measured'if bid else 'missing')

def data(rows,one=False):
    p=protocol()
    s={}
    for k in ('a',) if one else ('a','b'):
        end=p['split'if k=='a'else 'end']
        v=dict(cycle=15,as_of=end+1168,started=p['start']-1000,faults=0,faults_since_start=0,stale_pairs=0,saved=True)
        s[k]=dict(protocol=LOCK,phase=k,version='upgrade',retrieved=end+1222,health=v,
          digest='5'*64,events=[deepcopy(y)for y in rows if y['at']<end])
    return s

def play(rows,min_yes=10,limit='fractional',cost=20):
    p=protocol();x=checked(rows,p['start'],p['end'])
    return run(x,'combined',min_yes,limit,cost)

class Cases(unittest.TestCase):
    def test_everything(self):
        empty=summary(data([]))
        self.assertEqual(len(empty['cases']),36)
        self.assertTrue(all(not x['opened'] and x['cash']==START for x in empty['cases']))
        self.assertEqual(len(summary(data([],True))['cases']),12)
        x=play([alert(0,minimum=5)],limit='listed')
        self.assertEqual(x['count'],{'above size':1})
        self.assertEqual(x['net'],0)
        self.assertEqual(play([alert(minimum=None)])['count'],{'unknown minimum':1})
    def test_concurrent(self):
        rows=[alert(0,k,v)for k,v in zip(TEAMS,[10,10,12,11,11,10,11,10,10])]
        x=play(rows)
        self.assertEqual(x['count'],{'settled':3,'three slots':6})
        self.assertEqual([e['size']for e in x['events'][:3]],[820000,746000,671400])
        self.assertEqual(x['peak'],3)
        y=play(list(reversed(rows)))
        self.assertEqual(x,y)
        self.assertEqual([e['team']for e in summary(data(rows))['observations']['first'][:3]],['scaling','ai','defi'])
        self.assertEqual(play(rows,11)['count'],{'votes':5,'settled':3,'three slots':1})
    def test_deadline(self):
        def drawer(s):
            return play([alert(0,k,12,bid=90,lag=900)for k in TEAMS[:3]]+[alert(s,'ai',11)])
        self.assertEqual(drawer(1080)['opened'],3)
        self.assertEqual(drawer(1080.0001)['opened'],4)
        self.assertEqual(drawer(900)['opened'],3)
        self.assertEqual(drawer(1079)['opened'],3)
        x=drawer(1081)['events']
        self.assertEqual(x[3]['cash_before'],START+sum(r['net'] for r in x[:3]))
        self.assertEqual(x[3]['size'],x[3]['cash_before']//10)
    def test_reject_missing(self):
        x=play([alert(bid=None),alert(350,'gaming'),alert(1079,'ai'),alert(1200,'majors')])
        self.assertEqual(x['count'],{'unresolved':1,'reserved':2,'unevaluated':1})
        self.assertIsNone(x['net'])
        self.assertIsNone(x['remove_best'])
        self.assertEqual(x['opened'],3)
        self.assertEqual(x['settled'],0)
        z=play([alert(bid=None),alert(1200,'majors',11)],11)
        self.assertEqual(z['settled'],1)
        self.assertEqual(z['net'],14727)
        self.assertEqual(z['remove_best'],0)
    def test_no_peek(self):
        x=[alert(0,'ai',12,bid=None),alert(211,'defi'),alert(413,'networks'),alert(1080,'gaming')]
        y=deepcopy(x);y[0]=alert(0,'ai',12,bid=1e8)
        z=play(y)
        a=play(x)
        for key in ('size','cash_before','cash_after','slots'):
            self.assertEqual([e[key]for e in z['events']],[e[key]for e in a['events']])
    def test_minimum(self):
        r=[alert(0,minimum=.82),alert(1,'networks',minimum=.746),
           alert(2,'defi',minimum=.6714000001)]
        x=play(r,limit='listed')
        self.assertEqual(x['count'],dict(settled=2)|{'above size':1})
        self.assertEqual(play(r)['settled'],3)
        self.assertEqual(play(r,cost=0)['net'],44748)
        self.assertEqual(play([alert(bid=1,ask=3)])['net'],-547214)
    def test_resets(self):
        x=summary(data([alert(10799,'gaming',11,bid=100),alert(10800,'ai',10,bid=100)]))
        y={r['period']:r for r in x['cases']if r['minimum']=='fractional'and r['bps']==20 and r['floor']==10}
        self.assertEqual(y['second']['events'][0]['size'],820000)
        self.assertEqual(y['combined']['events'][1]['size'],746000)
        self.assertEqual(y['combined']['net'],-3132)
    def test_losses(self):
        x=play([alert(1200*j,bid=.00001) for j in range(17)])
        self.assertEqual(x['settled'],7)
        self.assertEqual(x['count']['cash'],10)
        self.assertTrue(3700000<=x['cash']<4200000)
        self.assertEqual(x['net'],x['remove_best'])
    def test_integrity(self):
        t=alert()['at']
        for key,value in [('yes',13),('yes',10.0),('state','waiting'),('team','stable'),('ask',False),
                        ('minimum',0),('ask',0),('bid',float('nan')),('mark',t+1081),('mark',t+899),
                        ('at',t-1),('symbol','BAD/SOL'),('secret',5)]:
            with self.assertRaises(ValueError):play([alert()|{key:value}])
        with self.assertRaises(ValueError):play([alert(),alert(1199)])
        with self.assertRaises(ValueError):play([alert(),alert(1,'networks',base='MAJORS')])
        with self.assertRaises(ValueError):play([alert(),alert()])
        with self.assertRaises(ValueError):summary(data([alert()])|dict(a=data([])['a']))
        with self.assertRaises(ValueError):load(b'{"a":1,"a":2}')
    def test_timing(self):
        for k in (1080,1109,2310,2500):
            z=data([alert()]);z['b']['retrieved']=protocol()['end']+k
            with self.assertRaises(ValueError):summary(z)
        self.assertEqual(len(summary(data([alert(0),alert(1200),alert(21600)]))['observations']['combined']),2)

if __name__=='__main__':unittest.main()
