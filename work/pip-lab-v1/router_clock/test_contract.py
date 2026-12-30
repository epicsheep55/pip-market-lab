"""No market access. Deceptive inputs and a full 22-visit in-memory schedule."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ledger import *
from visit import visit, validate, target
import copy, unittest

def sample(name='JUP',reverse=False,bridge=False):
    path='bridge' if bridge else 'direct'
    hops=[dict(inputMint=a,outputMint=b,poolId=c,feeMint=a,feeAmount='1',
               feeRate=25,lastPoolPriceX64='2001',remainingAccounts=[])
          for a,b,c in p.legs(name,reverse,path)]
    return dict(success=True,version='V1',data=dict(inputAmount='620000',actualInputAmount='620000',
            inputMint=hops[0]['inputMint'],outputMint=hops[-1]['outputMint'],
            routePlan=hops,swapType='BaseIn',slippageBps=75,priceImpactPct=0,
            outputAmount='1000000',otherAmountThreshold='992500',referrerAmount='0'))

class Payloads(unittest.TestCase):
    def test_all_directions(self):
        for name in names:
            for bridge in (False,True):
                if name=='WSOL' and bridge:continue
                r=[parse(p.encode(sample(name,x,bridge)),name,x,INPUT) for x in (False,True)]
                self.assertEqual(r[0],r[1])
                self.assertEqual(r[0]['minimum'],992500)
                self.assertEqual(len(r[0]['path']),1+int(bridge))
                self.assertNotIn('poolId',str(r))
    def test_wrong_top(self):
        for a,z in [('inputAmount','619999'),('actualInputAmount','619999'),('inputAmount',False),
                    ('slippageBps',75.0),('otherAmountThreshold','992501'),('swapType','BaseOut'),
                    ('priceImpactPct',-1),('priceImpactPct',True),('priceImpactPct',1.001),
                    ('referrerAmount','1'),('inputMint','x'),('outputMint','bad'),
                    ('outputAmount',0),('outputAmount','-1'),('outputAmount','1e6'),
                    ('otherAmountThreshold','0992500'),('fake','extra')]:
            data=sample();data['data'][a]=z
            with self.subTest(a=a,z=z),self.assertRaises(Invalid):parse(p.encode(data),'JUP',False,INPUT)
    def test_hops(self):
        for field,z in [('inputMint','bad'),('outputMint','bad'),('feeMint','bad'),
                        ('feeRate',True),('feeRate',10000),('feeAmount',1),('feeAmount','-1'),
                        ('poolId','1'*32),('poolId','0'*44),('poolId','1'),('poolId',p.identity()[0]['USDC'])]:
            data=sample(bridge=True)
            data['data']['routePlan'][0][field]=z
            with self.subTest(field=field),self.assertRaises(Invalid):parse(p.encode(data),'JUP',False,INPUT)
        data=sample(bridge=True)
        hops=data['data']['routePlan']
        hops[0]['poolId']=hops[1]['poolId']
        with self.assertRaises(Invalid):parse(p.encode(data),'JUP',False,INPUT)
        for routes in ([],[{}, {}, {}],None):
            data=sample();data['data']['routePlan']=routes
            with self.assertRaises(Invalid):parse(p.encode(data),'JUP',False,INPUT)
    def test_fail_closed(self):
        for b in (b'{"success":false,"msg":"Rate exceeded"}',b'{"success":false,"error":"Forbidden"}'):
            with self.assertRaisesRegex(Invalid,'denied'):parse(b,'RAY',True,120)
        for b in (b'{"data":null,"data":null}',b'{}',b'{"success":true,"data":NaN}',b'zz',b'x'*33000):
            with self.assertRaises(Invalid):parse(b,'JUP',False,INPUT)
        for bad in [True,0,-1,2**64,1.0]:
            with self.assertRaises(Invalid):target('JUP',True,bad)
        with self.assertRaises(Invalid):target('RAY',False,610000)
        self.assertTrue(target('RAY',False,INPUT).startswith('/compute/swap-base-in?'))

class Sim:
    def __init__(self,i,mode=None):
        self.i=i;self.ms=tick(i)+2000;self.n=0;self.mode=mode
    def pause(self,seconds): self.ms+=round(seconds*1000)
    def read(self,name,reverse,qty,sent):
        if self.mode=='denied' and self.n==1: raise Invalid('denied')
        if self.mode=='missing' and not reverse and name=='RAY':raise OSError('test')
        if self.mode=='unpriced' and self.n==1:
            self.n+=1
            raise Invalid('clock')
        self.ms+=50
        self.n+=1
        if self.mode=='late':self.ms+=WIDTH
        if not reverse:
            expected=2000000+self.i*10000+names.index(name)*1000
        else:
            expected=627000+(0 if self.mode=='tie' else [17000,3000,9000,33000][names.index(name)])
        if reverse and self.mode=='negative':expected=627000
        key=name+('alt' if self.mode=='switch' and reverse else '')
        return dict(status='ok',server=sent//1000*1000,got=self.ms,expected=expected,
                    minimum=expected*9925//10000,path=[digest(key.encode())])
    def go(self,prior):
        return visit(self.i,prior,'f'*64,self.read,lambda:self.ms,self.pause)

def series(n=N,mode=None,miss=()):
    prior=[]
    for i in range(n):
        prior.append(None if i in miss else Sim(i,mode).go(prior))
    return prior

class Synthetic(unittest.TestCase):
    def test_time_and_caps(self):
        self.assertEqual(sum(len(list(labels(i))) for i in range(N)),580)
        self.assertEqual(max(len(list(labels(i))) for i in range(N)),28)
        self.assertEqual([n['locked']for n in hurdles()],[0,126436,252871,0,46778,93555])
        self.assertEqual([n['fits_first_cap']for n in hurdles()],[True,True,False,True,True,True])
        for d in (1,3,20):
            for r,yes in ((-300000,True),(300000,True),(-300001,False),(300001,False)):
                self.assertEqual(intime(d,d*STEP+r,0),yes)
        self.assertFalse(intime(0,0,1))
        self.assertTrue(intime(0,45000,0))
        self.assertFalse(intime(0,45001,0))
    def test_full(self):
        visits=series()
        z,rows=evaluate(visits,True)
        self.assertEqual(len(rows),656)
        self.assertEqual(z['sent'],580)
        self.assertEqual(z['primary_status'],'positive_one_day')
        a=z['choices'][z['primary']]
        self.assertEqual(a['coverage'],{'complete':20})
        self.assertEqual(len(a['selected']),20)
        self.assertEqual(a['cash_paired']['total'],20*(644000*9925//10000-626200))
        self.assertEqual(a['sequence']['ending'],MONEY+a['cash_paired']['total'])
        self.assertEqual(a['cash_paired']['removed'],1)
        self.assertTrue(all(c['asset']=='JUP' for c in a['selected']))
        self.assertEqual(z['groups']['1.minimum.minimum']['noncontrol']['complete'],63)
        self.assertEqual(z['groups']['3.minimum.minimum']['noncontrol']['complete'],57)
        self.assertEqual(z['choices']['3.minimum.minimum.standard.separate']['sequence']['eligible'],6)
        self.assertIsNone(z['choices']['3.minimum.minimum.standard']['sequence'])
        self.assertEqual(z['choices']['1.expected.expected.standard']['all_selected_cash']['total'],20*17800)
        for i,record in enumerate(visits[1:-1],1):
            # A sale due anywhere must precede every new opening indication.
            last=max(v['got'] for k,v in record['quotes'].items() if k.split('.')[1]!='0')
            first=min(v['sent'] for k,v in record['quotes'].items() if k.endswith('.buy'))
            self.assertLess(last,first)
    def test_future_does_not_select(self):
        v=series(4)
        r=getq(v[1],'RAY',0,'minimum')
        r['minimum']=992500;r['expected']=1000000
        v[1]['selection']=rank(v[1])
        for i in range(4):validate(v[i],v[:i],i)
        z,rows=evaluate(v)
        self.assertEqual([r['asset']for r in z['choices'][z['primary']]['selected']],['JUP','RAY'])
        self.assertEqual(z['primary_status'],'incomplete')
    def test_alternatives(self):
        z,_=evaluate(series(mode='negative'),True)
        a=z['choices'][z['primary']]
        self.assertLess(a['cash_paired']['total'],0)
        self.assertGreater(z['choices']['1.expected.expected.standard']['cash_paired']['total'],0)
        self.assertEqual(a['verdict'],'failed')
        self.assertEqual(a['uniform_x3']['total'],0)
        self.assertEqual(a['selected'][1]['asset'],'JUP')
        z,_=evaluate(series(mode='switch'),True)
        self.assertEqual(z['groups']['1.minimum.minimum']['noncontrol']['switched'],63)
    def test_missed(self):
        z,_=evaluate(series(miss=(2,)),True)
        main=z['choices'][z['primary']]
        self.assertEqual(main['coverage'],dict(choice_unavailable=2,no_signal=1,complete=17))
        self.assertIsNone(main['sequence'])
        self.assertEqual(main['verdict'],'incomplete')
        z,_=evaluate(series(mode='missing'),True)
        self.assertEqual(z['choices'][z['primary']]['coverage'],{'no_signal':20})
        self.assertIsNone(z['choices'][z['primary']]['cash_paired']['total'])
        z,_=evaluate([None]*N,True)
        self.assertEqual(z['sent'],0)
        self.assertEqual(z['primary_status'],'incomplete')
    def test_delayed_only(self):
        v=series(1,'unpriced')
        v.append(Sim(1).go(v))
        result,_=evaluate(v)
        r=result['groups']['1.minimum.minimum']['JUP']
        self.assertEqual(r['complete'],0)
        self.assertEqual(r['delayed_only_net']['standard']['n'],1)
        self.assertEqual(r['immediate_vs_delayed']['n'],0)
        self.assertIsNone(v[0]['selection'])
    def test_denial(self):
        a=series(1,'denied')[0]
        self.assertTrue(a['halted'])
        self.assertEqual(sum('sent' in q for q in a['quotes'].values()),2)
        self.assertIsNone(a['selection'])
        a['halted']=False
        with self.assertRaises(Invalid):validate(a,[],0)
    def test_source_mutation(self):
        for key,value in [('qty',9999),('qty',True),('minimum',1),('expected',1),('server',0),
                          ('path',['z'*64]),('sent',11),('got',0),('path',[])]:
            v=series(2)
            v[1]['quotes']['JUP.1.minimum'][key]=value
            with self.subTest(k=key),self.assertRaises(Invalid):validate(v[1],v[:1],1)
        v=series(1)
        v[0]['selection']='RAY'
        with self.assertRaises(Invalid):validate(v[0],[],0)
    def test_late(self):
        a=series(1,'late')[0]
        self.assertEqual(a['quotes']['JUP.0.buy']['status'],'timeout')
        self.assertEqual(a['quotes']['JUP.0.minimum']['status'],'absent_lot')
        self.assertEqual(a['quotes']['PYTH.0.buy']['status'],'visit_end')
    def test_winner(self):
        a=paired_gain([(1,-4),(3,30),(5,-4)],3)
        self.assertEqual(a['total'],22)
        self.assertEqual(a['without'],-8)
        self.assertEqual(a['removed'],3)
        self.assertIsNone(paired_gain([],0)['total'])
        self.assertIsNone(paired_gain([(1,55)],1)['without'])
    def test_solvency(self):
        records=series()
        for r in records[1:]:
            q=r['quotes']['JUP.1.minimum']
            q.update(expected=1000,minimum=992)
        z,_=evaluate(records,True)
        self.assertIsNone(z['choices'][z['primary']]['sequence']['ending'])

if __name__=='__main__':unittest.main()
