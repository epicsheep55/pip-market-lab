import unittest,copy
from types import SimpleNamespace
from measure import (F,raw,HERE,BANKS,cap,leg,linked,rr,price,comparison,summarize,
                     classify,calculate,saved,library,encode,read,ASSETS)
import verify as v
P=F(60)
class Capital(unittest.TestCase):
    def test_fees_usdc_units(self):
        self.assertEqual(rr(500000,500000,P,P,5000),-12)
        self.assertEqual(rr(500000,500000,P,P,50000),-120)
    def test_two_different_sol_prices(self):
        self.assertEqual(rr(500000,500605,P,F(61),5000),0)
        self.assertGreater(rr(500000,500606,P,F(61),5000),0)
    def test_untouched_pool_cost(self):
        self.assertEqual(rr(500000,499900,P,F(61),0),-2)
    def test_none(self):
        for m in [(None,P,1),(P,None,1),(P,P,None)]:
            self.assertIsNone(rr(500000,m[2],m[0],m[1],5000))
    def test_tiny_charge(self):
        self.assertLess(rr(500000,500000,F(1,1000),F(1,1000),5000),0)
    def test_invalid(self):
        for m in (1.2,False,-1,0):
            with self.assertRaises(ValueError):rr(500000,m,P,P,5000)
        with self.assertRaises(ValueError):cap(820000,P,False,0)
    def test_total(self):
        self.assertTrue(cap(817000,P,50000,0))
        self.assertFalse(cap(817001,P,50000,0))
        self.assertTrue(cap(820000,P,0,0))
        self.assertFalse(cap(820000,P,5000,0))
    def test_reserve(self):
        self.assertTrue(cap(750000,P,5000,767350))
        self.assertFalse(cap(750000,P,5000,1521825))
        self.assertTrue(cap(620000,P,5000,1521825))
        self.assertIsNone(cap(750000,None,5000,0))
    def test_different_deposits(self):
        sol=F('44.70')
        for held,expect in [(1521825,False),(1508950,True)]:
            cost=F('0.75')+(held+50000)*sol/10**9
            self.assertEqual(cost<=F('0.82'),expect)
    def test_equal_gross_different_net(self):
        self.assertLess(rr(420000,420525,P,P,5000),0)
        self.assertGreater(rr(500000,500625,P,P,5000),0)
        self.assertEqual(rr(420000,420525,P,P,0),rr(500000,500625,P,P,0))
    def test_ratio(self):
        c=rr(420000,420000,P,P,5000);d=rr(500000,500000,P,P,5000)
        self.assertLess(c,d)
    def test_ticket(self):
        with self.assertRaises(ValueError):price(None,{},None,'RAY','bridge',500000.0)
        with self.assertRaises(ValueError):price(None,{},None,'RAY','bridge',420001)
    def test_known(self):
        self.assertEqual(classify(0,0),'both')
        self.assertEqual(classify(None,0),'larger_only')
        self.assertEqual(classify(1,None),'smaller_only')
        self.assertEqual(classify(None,None),'neither')
    def test_times(self):
        for sec,slot,ok in [(None,2,False),(899,2,False),(900,2,True),(1140,2,True),(1141,2,False),(1000,1,False)]:
            self.assertEqual(linked({'clock':0,'bank':1},{'clock':sec,'bank':slot}),ok)
    def test_wrong_path(self):
        def step(kind):
            return {'available':True,'atoms':500,'legs':[{'pool':kind,'received':500,'gross':620000}]}
        stub=SimpleNamespace(compare_leg=lambda *args:step('RAY-USDC'),certify=lambda *args:1)
        snap={'clock':2,'bank':3,'pools':{}}
        with self.assertRaises(ValueError):leg(stub,snap,'PYTH','direct',620000,False)
        with self.assertRaises(ValueError):leg(stub,snap,'RAY','direct',500000,False)
        with self.assertRaises(ValueError):leg(stub,snap,'RAY','bridge',620000,True)
    def test_back_lot_only(self):
        calls=[]
        def one(bank,asset,way,mode,amount,reverse):
            calls.append((amount,reverse))
            out=237 if not reverse else 415000
            return dict(available=True,atoms=out,legs=[dict(pool='JUP-USDC',gross=amount,received=out)])
        x=SimpleNamespace(compare_leg=one,certify=lambda *args:1,mark=lambda d:P)
        a={'clock':50,'bank':1,'pools':{}}
        b={'clock':1050,'bank':2,'pools':{}}
        got=price(x,a,b,'JUP','direct',420000)
        self.assertEqual(calls,[(420000,False),(237,True)])
        self.assertEqual(got['lot'],237)
        self.assertEqual(got['sale'],415000)
        calls.clear();b['clock']=1550
        missed=price(x,a,b,'JUP','direct',420000)
        self.assertEqual(calls,[(420000,False)])
        self.assertTrue(missed['tests'][0]['fit'])
        self.assertIsNone(missed['tests'][0]['bps'])
class Records(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        packs=HERE.parents[3]/'outputs/Pip-Leap'
        cls.blobs={n:raw(packs/c/n)for c,n,fp,sz in BANKS}
        cls.doc=read(raw(HERE/'Results.json'))
    def test_all(self):
        self.assertEqual(encode(calculate(self.blobs)),encode(self.doc))
        self.assertEqual(v.independent(self.doc),66)
        self.assertEqual(len(v.cases(self.doc).splitlines()),793)
    def test_wrong_bank(self):
        altered=dict(self.blobs)
        altered['Depth-kit.zip']+=b' '
        with self.assertRaises(ValueError):calculate(altered)
    def test_prices_and_marks(self):
        for sheet in self.doc['sheets']:
            for side in ('small','large'):
                pairs=[r for r in sheet['rows']if r[side]['sale']is not None]
                self.assertEqual(len(pairs),25)
                self.assertTrue(all(None not in r['sol']for r in pairs))
                marks=[F(r['sol'][0])for r in sheet['rows']if r['sol'][0]]
                self.assertEqual((round(float(min(marks)),2),round(float(max(marks)),2)),(59.44,60.75))
    def test_repeat(self):
        x=copy.deepcopy(self.doc)
        x['sheets'][0]['rows'][2]=x['sheets'][0]['rows'][0]
        with self.assertRaises(ValueError):v.independent(x)
    def test_unpriced_unmatched(self):
        r=copy.deepcopy(next(v for v in self.doc['sheets'][0]['rows']if v['comparisons'][0]['priced']=='both'))
        for t in r['large']['tests']:t['bps']=None
        r['comparisons'][0]=comparison(r['small'],r['large'],0)
        x=summarize([r],0)
        self.assertEqual(x['same_prices'],0)
        self.assertEqual(x['available'],{'smaller_only':1})
        self.assertIsNone(x['middle_delta'])
        self.assertEqual(x['positive'],{})
    def test_tamper(self):
        for name,value in [('bps','28'),('fit',False),('with_deposit',False),('charge',0)]:
            x=copy.deepcopy(self.doc)
            row=next(r for r in x['sheets'][0]['rows'] if r['comparisons'][0]['priced']=='both')
            row['small']['tests'][0][name]=value
            with self.assertRaises(ValueError):v.independent(x)
    def test_forecast(self):
        for s in self.doc['sheets']:
            allcols=s['summary'];main=allcols[0]
            self.assertEqual(main['positive'],{'neither':25})
            self.assertEqual(main['windows'],6)
            self.assertEqual(main['available'],{'both':25,'neither':41})
            self.assertEqual(allcols[2]['positive'],dict(both=4,neither=21))
    def test_drop_amount(self):
        v1=self.doc['sheets'][1]['rows'][0]
        v0=self.doc['sheets'][0]['rows'][0]
        with self.assertRaises(ValueError):comparison(v0['small'],v1['large'],0)
if __name__=='__main__':unittest.main()
