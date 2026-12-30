"""Invented accounts and dates only."""
import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from model import D,Split,stage,release_claims,near,YEARS,solve
class Test(unittest.TestCase):
    def test_recovery(self):
        a=Split('save')
        self.assertEqual(a.settle(D(79999),'m1'),(79999,0))
        self.assertEqual(a.settle(D(80000),'m2'),(48000,32000))
        self.assertEqual(a.first,'m2')
        self.assertEqual(a.settle(D(15555),'m3')[1],0)
        self.assertEqual(a.settle(D(48000),'m4')[1],0)
        self.assertEqual(a.settle(D(63000),'m5'),(51000,12000))
    def test_cash(self):
        a=Split('spend')
        a.settle(D(95000),'a')
        self.assertEqual(a.pay(2020),0)
        self.assertEqual(a.pay(2021),4000)
        self.assertEqual(a.pay(2021),0)
        self.assertEqual(a.core,40000)
        self.assertEqual(a.settle(D(51000),'b'),(51000,0))
        self.assertEqual(a.settle(D(56000),'c')[1],4000)
        self.assertEqual(a.pay(2023),4000)
        self.assertEqual(a.core,40000)
    def test_core_first(self):
        a=Split('spend')
        a.settle(D(80000),'x')
        self.assertEqual(a.pay(2022),0)
        a.settle(D(57999),'y')
        self.assertLess(a.core,40000)
        self.assertEqual(a.pay(2023),0)
    def test_tickets(self):
        fee=D('.002')
        for s in [['A','B'],['A','B','C']]:
            c,t,f=stage(D(40000),s,fee)
            near(c+len(s)*t+f,D(40000))
            near(t*fee*len(s)+len(s),f)
        for size,slots in [(D(8),['X','Y','Z']),(D(78),['X','Y']),(D(99),['X','X','Z'])]:
            self.assertRaises(ValueError,stage,size,slots,fee)
    def test_exact_minimum(self):
        c,t,f=stage(D('78.15'),['A','B','C'],D('.002'))
        self.assertEqual(t,25)
        self.assertEqual(f,D('3.15'))
    def test_claims(self):
        r=[('2022-01-01',D(10)),('2022-01-04',D(5)),('2022-02-13',D(4))]
        c,l=release_claims(r,'2022-01-04')
        self.assertEqual(c,10)
        self.assertEqual(l,r[1:])
        d,m=release_claims(l,'2022-01-05')
        self.assertEqual(d,5)
        self.assertEqual(m,r[2:])
    def synthetic(self,events=(),one=D(1)):
        t,q,h,k={},{},{},{}
        for y in YEARS:
            h[y]=['X','Y','Z']
            for i in range(13):t[y,i]=f'{y}-{i:02}-28'if i else f'{y-1}-12-28'
            for j in h[y]:q[y,j]=[D(1)]+[one]*12
            k[y]=f'{y+1}-01-03'
        return solve((t,q,h,events,k),'standard','none','reinvest')
    def test_flat(self):
        r,s,b=self.synthetic()
        self.assertEqual(r[0]['net'],r[11]['net'])
        self.assertEqual(b['completed'],30)
        self.assertEqual(s[1]['growth'],r[11]['awaiting_sale'])
        self.assertEqual(b['full']['negative'],10)
        self.assertEqual(b['full']['positive'],0)
        near(sum(t['fee']for t in r),D('40000')-r[-1]['net'])
        near(r[11]['liquidate'],D(0))
        self.assertEqual(len(s),11)
    def test_january_cannot_capture(self):
        r,s,v=self.synthetic(one=D(4))
        a,b,c=self.synthetic()
        self.assertEqual(v['end'],c['end'])
        self.assertTrue(all(i['gain']==j['gain'] for i,j in zip(r,a)))
    def test_missed_distribution(self):
        r,s,v=self.synthetic([(2020,'X','2020-01-28','2020-02-06',D('.05'))])
        a,b,c=self.synthetic()
        self.assertEqual(v,c)
    def test_late_dividend(self):
        r,s,v=self.synthetic([(2020,'Y','2020-12-16','2021-01-03',D('.01'))])
        a,b,c=self.synthetic()
        self.assertTrue(r[59]['awaiting_dividend']>0)
        self.assertEqual(s[5]['growth'],b[5]['growth'])
        self.assertGreater(r[60]['growth_cash'],a[60]['growth_cash'])
        self.assertEqual(r[60]['awaiting_dividend'],0)
        self.assertEqual(r[60]['growth_cash'],r[59]['awaiting_dividend'])
        self.assertEqual(v['dividends'],1)
    def test_guard(self):
        self.assertRaises(ValueError,Split,'any')
        a=Split('reinvest')
        self.assertEqual(a.settle(D(200000),'start'),(200000,0))
if __name__=='__main__':unittest.main()
