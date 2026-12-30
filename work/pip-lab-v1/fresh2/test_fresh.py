import unittest
from compare import *
import receive
def record(stamp=START*1000,cut=0,active=True):
    q='1'if active else'0'
    return f'{stamp},1,1,1,1,{q},{stamp+H*1000-1-cut},{q},{q},{q},{q},0\n'
def fixture(rows,member=None):
    name=basename('BTCUSDT','2018-01')
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w')as z:z.writestr(member or name[:-4]+'.csv',rows.encode())
    v=buf.getvalue()
    return ('BTCUSDT','2018-01',v,(sha(v)+'  '+name).encode())
class Reader(unittest.TestCase):
    def test_lost(self):
        f=fixture(record()+record((START+3600)*1000,2)+record((START+7200)*1000,0,False))
        a,k=parsed(*f)
        self.assertEqual((len(a),k['partial'],k['inactive'],k['missing']),(1,1,1,743))
        self.assertEqual(a[0],(1.,)*7)
    def test_impossible(self):
        for bad in (record()*2,record(START*1000-3600000),record().replace(',1,1,1,1,',',1,1,3,1,')):
            with self.assertRaises(ValueError):parsed(*fixture(bad))
    def test_taker(self):
        cols=record().strip().split(',')
        cols[9]='0'
        a,v=parsed(*fixture(','.join(cols)+'\n'))
        self.assertFalse(a)
        self.assertEqual(v['inconsistent'],1)
    def test_exact_demand(self):
        h=[(1,1,1,100,1,1,.6)]*168
        for i in range(-6,0):h[i]=(1,1,1,108,1.5,1,.9)
        self.assertTrue(limits15(h))
        h[-1]=(1,1,1,108.00000001,1.5,1,.9)
        self.assertFalse(limits15(h))
        h[-1]=(1,1,1,108,1.49,1,.9)
        self.assertFalse(limits15(h))
    def test_off_hour(self):
        a,z=parsed(*fixture(record(START*1000+1)))
        self.assertEqual((a,z['unaligned'],z['missing']),({},1,744))
        a,z=parsed(*fixture(record()+record(START*1000+1)))
        self.assertEqual((a,z['overlap'],z['missing']),({},2,744))
        a,z=parsed(*fixture(record()+record(START*1000+2500000)+record(START*1000+H*1000)))
        self.assertEqual((a,z['overlap']),({},3))
    def test_unsafe(self):
        with self.assertRaises(ValueError):parsed(*fixture(record(),'other.csv'))
        f=fixture(record())
        with self.assertRaises(ValueError):parsed(*f[:-1],b'z'+f[-1][1:])
        with self.assertRaises(ValueError):basename('SOLUSDT','2018-01')
        with self.assertRaises(ValueError):basename('BTCUSDT','2017-01')
    def test_access_and_availability(self):
        for status in [403,404,429,451]:
            c=receive.httpx.Client(transport=receive.httpx.MockTransport(lambda req:receive.httpx.Response(status)))
            with c:
                p=receive.Public(c)
                if status==404:self.assertIsNone(p.read('BTCUSDT','2018-02',True))
                else:
                    with self.assertRaises(receive.Paused):p.read('BTCUSDT','2018-02',True)
                self.assertEqual(p.requests,1)
    def test_schedule(self):
        self.assertEqual((len(SCHEDULE),SCHEDULE[0],N),(2796,744,17520))
        self.assertTrue(all(t%6==0 for t in SCHEDULE))
class Ranking(unittest.TestCase):
    def setUp(self):
        self.obs=[[.01,.02,.03,.04,.05,0,1.5,.56]+[0]*7 for j in range(7)]
    def test_market_coverage(self):
        for k in range(1,16):self.assertIsNone(pick(k,self.obs[:3]+[None]*4,22))
    def test_rank_and_tie(self):
        self.assertEqual(pick(13,self.obs,None),0)
        self.obs[5][4]=.6
        self.assertEqual(pick(13,self.obs,None),5)
        self.obs[ROSTER.index('BTCUSDT')][4]=0
        self.assertIsNone(pick(13,self.obs,None))
    def test_breadth(self):
        for x in self.obs[:3]:x[2]=0
        for k in [13,15]:self.assertIsNone(pick(k,self.obs,None))
        self.obs[0][2]=.04
        for k in [13,15]:self.assertEqual(pick(k,self.obs,None),0)
    def test_dip(self):
        self.obs[4][1]=-.04;self.obs[3][1]=-.05
        self.assertEqual(pick(14,self.obs,None),3)
        self.obs[3][0]=0
        self.assertEqual(pick(14,self.obs,None),4)
    def test_demand(self):
        self.obs[5][7]=.72
        self.assertEqual(pick(15,self.obs,None),5)
        self.obs[5][1]=.09
        self.assertEqual(pick(15,self.obs,None),0)
        self.obs[0][7]=.55
        self.assertEqual(pick(15,self.obs,None),1)
    def test_no_mood(self):
        self.obs[5][2]=-.1
        self.assertIsNone(pick(8,self.obs,None))
        self.assertEqual(pick(8,self.obs,26),5)
class Fake:
    syms=ROSTER;n=N;start=START
    def __init__(self,data):self.p=data
    def col(self,j,i,k):return self.p.get((j,i,k),self.p.get((j,i),1.))
class Cases(unittest.TestCase):
    def run_one(self,values=None,triggers=None,delay=1):
        return path(Fake(values or {}),triggers or [(744,0)],13,'2018-02','2018-03',delay,CASES[0],'month')
    def test_flat(self):
        v=self.run_one()
        self.assertEqual(v['net'],-8678)
        self.assertEqual(v['btc'],v['net'])
        self.assertEqual(v['draw'],8678)
        self.assertEqual(v['without_sale'],v['net'])
    def test_omission(self):
        v=self.run_one({(0,841):1.4})
        self.assertEqual(v['without_sale'],0)
        self.assertEqual(v['without_asset'],0)
        self.assertEqual(v['without_month'],0)
        self.assertEqual(v['net'],m.cost(620000,1.4,20,3100))
    def test_delay(self):
        v=self.run_one({(0,841):1.4},delay=2)
        self.assertEqual(v['net'],-8678)
        self.assertEqual(v['sales'][0][2],FIRST+7200)
    def test_unknown(self):
        v=self.run_one({(0,841):0},[(744,0),(890,1)])
        self.assertEqual(v['n'],0)
        self.assertIsNone(v['net'])
        self.assertIsNone(v['without_sale'])
        self.assertEqual(v['gap']['unknown'],START+841*3600)
    def test_missed_entry(self):
        v=self.run_one({(0,745):0},[(744,0),(750,1)])
        self.assertEqual((v['audit']['no_entry'],v['n']),(1,1))
    def test_decimal_stop(self):
        d={(0,745):3.4,(0,745,2):2.89}
        v=self.run_one(d)
        self.assertEqual((v['sales'][0][4],v['sales'][0][3]),('stop',FIRST+3600))
        above={(0,745):3.4,(0,745,2):2.89000001,(0,746):3.4}
        self.assertGreater(self.run_one(above)['sales'][0][3],FIRST+3600)
    def test_stops(self):
        for p,ratio in [({(0,750):.77},.77),({(0,750,2):.81},.85)]:
            v=self.run_one(p,[(744,0),(750,1)])
            self.assertEqual(v['net'],m.cost(620000,ratio,20,3100))
            self.assertEqual(v['audit']['held'],1)
    def test_end(self):
        self.assertEqual(self.run_one(triggers=[(744+28*24-97,0)])['n'],0)
        self.assertEqual(self.run_one(triggers=[(744+28*24-98,0)])['n'],1)
    def test_no_reference(self):
        v=self.run_one({(ROSTER.index('BTCUSDT'),745):0})
        self.assertIsNone(v['btc'])
    def test_interruption(self):
        v=self.run_one({(ROSTER.index('BTCUSDT'),750):0})
        self.assertIsNone(v['btc'])
        self.assertEqual(v['btc_endpoints'],-8678)
    def test_criteria(self):
        rows=[]
        for k in range(1,16):
            a=[dict(arm=k,n=100,net=k,delay=d,cost=f[0],without_sale=1,without_month=1,without_asset=1,btc=0,gap=None)
                   for d in (1,2)for f in CASES]
            rows.append(dict(arm=k,all=a,years=[dict(net=1),dict(net=1)],monthly=[]))
        self.assertTrue(evaluate(rows,True)[12]['research_only'])
        self.assertFalse(evaluate(rows,False)[12]['research_only'])
        rows[12]['all'][0]['net']=10
        self.assertFalse(evaluate(rows,True)[12]['research_only'])
        rows[12]['all'][0]['net']=13
        rows[12]['all'][1]['net']=None
        self.assertFalse(evaluate(rows,True)[12]['research_only'])
if __name__=='__main__':unittest.main()
