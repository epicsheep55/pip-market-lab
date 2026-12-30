"""Synthetic evidence. Never calls a service, accesses the application or loads prices from disk."""
import sys,unittest,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import ledger as l
U=l.USD;TOTAL=l.START;DEPOSIT=754475*6129;FEE=50000*6129
Q=1_000_000
def response(qty,amount,offset,route='direct'):
    t=1798429980000+offset
    return dict(in_qty=qty,minimum=amount,expected=(amount*10000+9924)//9925,sent=t,got=t+100,
                server=(t//1000)*1000,path=route,status='ok')
def trade(immediate=610000,later=635000,qty=Q,route='direct'):
    return dict(buy=response(620000,qty,0,route),immediate=response(qty,immediate,2000,route),
                later=response(qty,later,3600000,route) if later else None)
def blocks(n=5,**kw):
    return [{a:trade(**kw)for a in l.ASSETS[:3]}for i in range(n)]
def run(b,case='reference',p='once',g='three',**options):
    return l.simulate(b,g,case,p,**options)
class Study(unittest.TestCase):
    def test_empty(self):
        b=blocks()
        for group in b:
            for v in group.values():v['buy']=None
        r=run(b)
        self.assertEqual((r['net'],r['hold'],r['skips'],r['checks']),(0,None,5,{'missing_pair':15}))
    def test_primary(self):
        r=run(blocks(10))
        gain=15000*100000
        self.assertEqual((r['bought'],r['sold'],r['reuses']),(10,10,9))
        self.assertEqual(r['selected'],['JUP']*10)
        self.assertEqual(r['closing'],TOTAL+10*gain-20*FEE-DEPOSIT)
        self.assertEqual(r['without_best'],r['net']-gain)
        self.assertEqual(r['hold'],TOTAL+gain-2*FEE-DEPOSIT)
        self.assertEqual(r['halves'],[5*gain-DEPOSIT-10*FEE,5*gain-10*FEE])
    def test_stress(self):
        r=run(blocks(),'stress')
        self.assertEqual(r['fees'],10*100000*6129)
        self.assertEqual(r['sales'],635000*99500*5)
    def test_never_touch_control(self):
        b=blocks()
        for row in b:row['WSOL']=trade(900000,1000000)
        self.assertEqual(run(b),run(blocks()))
    def test_missing_never_skipped(self):
        b=blocks(10)
        b[3]['JUP']['later']=None
        r=run(b)
        self.assertEqual((r['frozen'],r['sold'],r['bought'],r['fees']),(6,3,4,7*FEE))
        self.assertEqual((r['closing'],r['net'],r['halves'],r['without_best']),(None,None,[None,None],None))
        self.assertEqual(r['hold'],TOTAL+15000*100000-2*FEE-DEPOSIT)
        self.assertEqual(r['cash'],TOTAL+3*635000*100000-7*FEE-4*l.BASE-DEPOSIT)
    def test_earlier_loss_retained(self):
        b=blocks(10,later=601000)
        b[6]['JUP']['later']=None
        r=run(b)
        self.assertEqual(r['halves'],[-5*19000*100000-10*FEE-DEPOSIT,None])
    def test_later_blind(self):
        b=blocks()
        b[0]['RAY']=trade(615000,100)
        b[0]['PYTH']=trade(600000,1500000)
        self.assertEqual(run(b)['selected'][0],'RAY')
        b[0]['RAY']['later']=None
        self.assertEqual(run(b)['selected'],['RAY']+[None]*4)
    def test_different_hold(self):
        b=blocks()
        b[-1]['JUP']=trade(qty=Q+1)
        self.assertIsNone(run(b)['hold'])
        self.assertEqual(run(b)['sold'],5)
    def test_no_invention(self):
        b=blocks()
        b[0]['JUP']['later']['in_qty']-=1
        self.assertIsNone(run(b)['closing'])
        b[0]['JUP']=trade()
        b[0]['JUP']['later']['path']='bridge'
        self.assertEqual(run(b)['frozen'],4)
        self.assertEqual(run(blocks(route='bridge'))['skips'],5)
    def test_existing_first(self):
        for p,d in [('existing',0),('once',1),('always',5)]:
            self.assertEqual(run(blocks(),p=p)['deposits'],d*DEPOSIT)
    def test_rerank(self):
        b=blocks()
        b[1]['PYTH']=trade(620000)
        self.assertEqual(run(b,p='existing')['selected'][1],'PYTH')
        self.assertEqual(run(b,p='once')['selected'][1],'JUP')
        self.assertEqual(run(b,p='always')['selected'][1],'PYTH')
    def test_fresh_same_choices(self):
        b=blocks(10,later=520000)
        q=run(b)
        r=run(b,p='always',fixed=q['selected'])
        self.assertEqual(q['sold'],10)
        self.assertIsNotNone(r['incompatible'])
        self.assertIsNone(r['net'])
    def test_two_short_sales(self):
        b=blocks()
        for row in b[:2]:row['JUP']=trade(later=10000)
        q=run(b)
        r=run(b,p='always',fixed=q['selected'])
        self.assertEqual(q['paths'][1]['free'],672150022725)
        self.assertEqual(r['paths'][1]['free'],667525845450)
        self.assertEqual(r['incompatible'],dict(block=2,asset='JUP',reason='size'))
    def test_one_unit_changes_order(self):
        for low,winner in [(646241,'JUP'),(646242,'RAY')]:
            b=blocks(immediate=600000)
            b[1]['RAY']=trade(low)
            self.assertEqual(run(b)['selected'][1],winner)
            for p in ('existing','always'):
                self.assertEqual(run(b,p=p)['selected'][1],'RAY')
    def test_one_tenth(self):
        cost=(l.BASE+FEE+DEPOSIT)*10
        x=trade()
        sim=lambda balance:l.entry((x['buy'],x['immediate']),False,'reference','once',balance)[0]
        self.assertEqual(sim(cost),'ready')
        self.assertEqual(sim(cost-1),'size')
    def test_open_window(self):
        b=blocks()
        b[0]['JUP']['immediate']=response(Q,610000,20000)
        self.assertEqual(run(b)['selected'][0],'JUP')
        b[0]['JUP']['immediate']=response(Q,610000,20001)
        self.assertEqual(run(b)['selected'][0],'RAY')
    def test_sale_window(self):
        for lag,n in [(3509999,0),(3510000,5),(3690000,5),(3690001,0)]:
            b=blocks();b[0]['JUP']['later']=response(Q,620000,lag)
            self.assertEqual(run(b)['sold'],n)
    def test_floor(self):
        b=blocks(immediate=595129)
        self.assertEqual(run(b)['bought'],5)
        for value in b[0].values():value['immediate']=response(Q,595128,2000)
        self.assertEqual(run(b)['bought'],4)
    def test_profiles(self):
        b=blocks()
        before=copy.deepcopy(b)
        self.assertEqual(len(l.result(b)['plans']),16)
        self.assertEqual(before,b)
if __name__=='__main__':unittest.main()
