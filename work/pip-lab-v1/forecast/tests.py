import sys,unittest,random,csv,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from replay import T,score,rms,forecast,stream,run,summarize,parse,spreads,write,PAIRS
class Practice(unittest.TestCase):
    def test_constant(self):
        for x in [0,2,-3,90,-200,1e-24]:
            f=forecast([x]*30,[])
            self.assertEqual(f[4],f[5])
            self.assertEqual(f[4][0][2],.5)
            self.assertEqual(f[0][0][2],.5)
            for p,w in f:
                self.assertEqual(p,tuple(sorted(p,reverse=True)))
                self.assertLessEqual(max(p),.9900000001);self.assertGreaterEqual(min(p),.0099999999)
        self.assertEqual(rms([0]*12),.05)
    def test_strict(self):
        self.assertEqual(score(1,(0,)*5),(1,1,1,0,0))
        self.assertEqual(score(-2,(0,)*5),(0,0,0,0,0))
        self.assertEqual(score(2,(0,)*5),(1,1,1,1,0))
    def test_weights(self):
        x=[1,-1]*29
        losses=[(1,.15,.1,0)]*26
        a=forecast(x,[(1,0,.15,.8)]*2+losses)
        self.assertEqual(a,forecast(x,[(0,.4,.1,.2)]*2+losses))
        self.assertNotEqual(a,forecast(x,[(1,0,.15,.8)]*3+losses[:-1]))
        self.assertGreater(a[5][1][3],.999)
        self.assertEqual(a[4][0][2],.5)
    def test_pair_clock(self):
        p=[dict(SPY=100,QQQ=100) for _ in range(22)]
        p[10]['QQQ']=200
        self.assertEqual(spreads(p,'QQQ-SPY'),[100,-50])
    def test_future_spread(self):
        r=random.Random(98173)
        xs=[r.gauss(2,2) for _ in range(80)]
        a=list(stream(list(range(1000)),'A-B',xs))
        b=list(stream(list(range(1000)),'A-B',xs[:40]+[-24]*40))
        self.assertEqual(a[:70],b[:70])
        for u,v in zip(a[70:77],b[70:77],strict=True):
            self.assertNotEqual(u['mask'],v['mask'])
            for key in u:
                if key not in {'mask','loss','center'}:self.assertEqual(u[key],v[key])
        self.assertNotEqual(a[7*11+5]['w2'],b[7*11+5]['w2'])
    def test_rect(self):
        r=random.Random(777)
        p=[{name:r.uniform(100,105)for name in ['QQQ','SPY','GLD','XLE','GOOGL','NVDA']} for _ in range(2902)]
        rows=run(list(range(2902)),p)
        s=summarize(rows)
        self.assertEqual(len(rows),7280)
        self.assertEqual(s['span_start'],300);self.assertEqual(s['span_end'],2900)
        for label in ['Plain','Panel','Flat','Equal']:
            self.assertEqual(s['methods'][label]['n'],1040)
            self.assertEqual(sum(v['n']for v in s['bins'][label]['all']),5200)
            self.assertEqual(sum(v['n']for v in s['bins'][label]['center']),1040)
        self.assertEqual(s['methods']['Flat']['loss'],.25)
        for label in ['Plain','Local','Equal','Flat']:
            self.assertEqual(s['methods'][label]['direction'],.5)
        self.assertEqual(len(list(csv.DictReader(io.StringIO(write(rows).decode())))),7280)
        self.assertEqual(len(s['groups']),20)
        for name in PAIRS:
            self.assertEqual(s['removed']['Plain']['n'],988)
            self.assertEqual(s['omit'][name]['Reverse']['n'],780)
    def test_validation(self):
        for bad in [b'Date,x,y\n',b'foo\n',b'Date,SPY,QQQ\n']:
            with self.assertRaises(ValueError):parse(bad)
        for h,l in [([1.]*29,[]),([float('nan')]*30,[]),([0]*30,[(0,0,0,0)])]:
            with self.assertRaises(ValueError):forecast(h,l)
    def test_symmetry(self):
        x=[.25]*30
        a=forecast(x,[])
        b=forecast([-v for v in x],[])
        self.assertEqual(a[2],(b[3][0],a[2][1]))
        self.assertEqual(a[3][0],b[2][0])
        self.assertEqual(a[5],b[5])
        self.assertGreater(a[2][0][2],.5);self.assertLess(a[3][0][2],.5)
if __name__=='__main__':unittest.main()
