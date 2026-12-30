from pathlib import Path
import unittest,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ledger import *

class WholeShare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture=(HERE/'Synthetic.csv').read_bytes()
        cls.begin=dt.date(2014,1,2)
        cls.end=dt.date(2026,12,28)
    def test_size(self):
        for bp in (5,20):
            r=D(bp)/10000
            for p in (D('0.1'),D('2.1'),D('7.50'),D('340.123')):
                for n in (1,2,10,900):
                    limit=p*n*(1+r)+1
                    self.assertEqual(buy(limit,p,r),(n,limit))
                    self.assertEqual(buy(limit-D('0.0000001'),p,r)[0],n-1)
                    self.assertEqual(sale(n,p,r)-limit,-2-p*n*2*r)
            self.assertEqual(sale(0,D('8'),r),0)
            self.assertEqual(buy(D('.8'),D('.0001'),r),(0,0))
    def test_calendar(self):
        s,t=records(self.fixture,self.begin,self.end)
        self.assertEqual(len(s),3266)
        self.assertEqual(len(endpoints(s)),155)
        self.assertEqual(s[endpoints(s)[-1]],dt.date(2026,11,30))
        for d in ('2018-12-05','2025-01-09','2026-04-03','2022-06-20'):
            self.assertNotIn(dt.date.fromisoformat(d),s)
        self.assertIn(dt.date(2021,12,31),s)
        self.assertEqual(sha(self.fixture),SCENARIO)
    def test_bad_data(self):
        h,a,b,c,*tail=self.fixture.splitlines(keepends=True)
        for x in [b'',a+a+c,a+c,b+b+c,a+b+a,
            a.replace(b'GOOGL',b'GOOG'),a.replace(b'2014-01-02',b'2014-01-01'),
            a.replace(b'130,',b'NaN,'),a.replace(b'130,',b'0,'),
            a.replace(b'130,',b'-1,'),a.replace(b',1,',b',1.5,'),
            a[:-1]+b'2014-01-01\n',a+b+c+a]:
            with self.subTest(s=x[:55]),self.assertRaises(ValueError):
                records(h+x,self.begin,self.begin)
    def test_credit(self):
        d=[dt.date(2026,1,q)for q in (2,5,6,7)]
        q=(D(25),1,D(0),None)
        first=[(D(50),4,D(7),d[1]),(D(25),1,D(0),None),q]
        t=[first,[(D(25),2,D('0.5'),d[2]),q,q],[(D(25),1,D(1),None),q,q],
            [(D(25),1,D('0.125'),d[3]),q,q]]
        stage=[]
        a=simulate(d,t,{0,2},0,3,'index',101,0,'continuous',stage)
        self.assertEqual(stage[0][1],(2,0,0))
        self.assertEqual(stage[1][1],(4,0,0))
        self.assertEqual(stage[0][2:4],(0,0))
        self.assertEqual(stage[1][2:4],(0,2))
        self.assertEqual(stage[2][2:4],(2,4))
        self.assertEqual(stage[3][2:4],(D('2.5'),4))
        self.assertEqual(a['initial_cash'],0)
        self.assertEqual(a['sale'],99)
        self.assertEqual(a['proceeds'],D('101.5'))
        self.assertEqual(a['end_value'],D('105.5'))
        self.assertEqual(a['drawdown'],2)
        self.assertEqual(a['worst_month'],4)
    def test_no_purchase(self):
        dtm=[self.begin,self.end]
        t=[[(D('20'),1,D(2),self.begin)]*3]*2
        for p in PATHS:
            r=simulate(dtm,t,{1},0,1,p,8,20,'continuous')
            self.assertEqual((r['paid'],r['sale'],r['net'],r['end_value']),(0,0,0,8))
    def test_insufficient_months(self):
        t=[[(D('20'),1,0,None)]*3]*2
        with self.assertRaises(ValueError):simulate([self.begin,self.end],t,{1},0,1,'mix',8,20,'year')
if __name__=='__main__':unittest.main()
