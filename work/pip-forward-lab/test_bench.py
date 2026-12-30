from benchmark import *
import unittest
def price_row(p):
    t=p['startTime']
    return [t,'100','105','98','99','50',t+S*1000-1,'5000',10,'0','0','0']
def entry(i):return {'at':START+i*SPAN,'pick':{'test':'SOL'}}
def market():return {t:(100,110,94,101,1600)for t in range(START-61*S,END,S)}
class Test(unittest.TestCase):
    def test_ranges(self):
        for k in MAJORS:
            a,b=fmt_range(k,'a'),fmt_range(k,'b')
            self.assertEqual(a['endTime']+1,b['startTime'])
            self.assertEqual(b['endTime']+1,END*1000)
            self.assertEqual((a['limit'],b['limit']),(189,128))
            self.assertEqual(a['symbol'],k+'USDC')
            r=httpx.Request('GET',URL,params=a)
            self.assertEqual(r.url,httpx.URL(URL+'?'+urlencode(a)))
        with self.assertRaises(ValueError):fmt_range('random','a')
    def test_candle_ranges(self):
        p=fmt_range('SOL','a')
        row=price_row(p)
        z=decode([row],p)
        self.assertEqual(z[START-61*S],(100,105,98,99,5000))
        with self.assertRaises(ValueError):decode([row,row],p)
        for i,v in [(2,'97'),(5,'-4'),(7,'123'),(7,'1e999'),(6,p['endTime']),(0,5)]:
            bad=row.copy();bad[i]=v
            with self.assertRaises(ValueError):decode([bad],p)
    def test_fixed_entry_and_close(self):
        seq=market()
        seq[START]=(50,150,20,60,12000)
        seq[END-S]=(101,130,100,120,1200)
        z=passive(seq,END)
        self.assertAlmostEqual(z['total'],.2)
        self.assertAlmostEqual(z['gross'],.2*float(STAKE))
        self.assertAlmostEqual(z['breakeven'],1/6)
        self.assertEqual(z['dd'],0)
        seq.pop(MID-S)
        z=passive(seq,END)
        self.assertIsNone(z['dd'])
        self.assertIsNone(z['b'])
    def test_raw_stop(self):
        quotes={'SOL':market()}
        quotes['SOL'][START+S]=(100,110,81,109,2500)
        z=isolated(quotes,[entry(0)],'test')
        self.assertEqual(z['exits'],1)
        self.assertTrue(z['marks'][0]['stopped'])
        self.assertAlmostEqual(z['mean'],-.19)
    def test_costs_and_repeat_limit(self):
        quotes={'SOL':market()}
        z=isolated(quotes,[entry(0),entry(1),entry(2)],'test')
        self.assertEqual(z['exits'],2)
        self.assertEqual(z['skipped'],1)
        self.assertAlmostEqual(z['gross'],.02*float(STAKE))
        self.assertAlmostEqual(z['low'],2*float(STAKE)*(.998*1.01-1))
        self.assertLess(z['same'],0)
        del quotes['SOL'][START+2*S]
        z=isolated(quotes,[entry(0),entry(2)],'test')
        self.assertTrue(z['unresolved'])
        self.assertEqual(z['exits'],0)
if __name__=='__main__':unittest.main()
