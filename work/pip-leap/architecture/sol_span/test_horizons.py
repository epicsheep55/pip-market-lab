from paths import *
import unittest
Q=10**8
def fixture(px=60,length=173):
    return [(px*Q,px*Q,px*Q,px*Q)]*length
class Tests(unittest.TestCase):
    def test_period(self):
        self.assertEqual(N,815)
        symbols=list(inputs())
        self.assertEqual(len(symbols),50)
        self.assertEqual(sum(n for t,n,k in symbols),815)
        self.assertEqual(symbols[-1][2],'SOLUSDC-5m-2026-12-24')
        self.assertEqual(symbols[0][2],'SOLUSDC-5m-2024-10')
    def test_units(self):
        self.assertEqual(coin(1_000_000,100*Q,0),10_000_000)
        self.assertEqual(proceeds(10_000_000,100*Q,0),1_000_000)
        self.assertEqual(coin(1_000_000,100*Q,20),9_980_000)
        self.assertEqual(proceeds(9_980_000,100*Q,20),996004)
        for bad in (False,0,1.1,-50):
            self.assertRaises(ValueError,coin,P,bad,0)
            self.assertRaises(ValueError,proceeds,bad,100,0)
    def test_full_balance(self):
        r=closeout(fixture(100),OPTIONS[0])
        self.assertEqual(r['short']['net'],r['long']['net'])
        self.assertEqual(r['long']['net'],(r['long']['received']-P-10000)*T)
        self.assertFalse(r['possible'])
    def test_cadence(self):
        q=fixture(100);q[4]=(99*Q,)*4;q[172]=(115*Q,)*4
        r=closeout(q,OPTIONS[1])
        self.assertEqual(r['short']['index'],4)
        self.assertEqual(r['long']['index'],172)
        self.assertLess(r['short']['net'],0)
        self.assertGreater(r['long']['net'],0)
        self.assertEqual(r['advantage'],r['long']['net']-r['short']['net'])
    def test_mark_cost(self):
        q=fixture(100);q[-1]=(200*Q,)*4
        r=closeout(q,OPTIONS[0])
        self.assertEqual((r['short']['received']-P)*T-r['short']['net'],20000*T)
        self.assertEqual((r['long']['received']-P)*T-r['long']['net'],20000*T)
    def test_stop_gap(self):
        q=fixture(100);q[2]=(100*Q,100*Q,85*Q,95*Q)
        q[3]=(76*Q,)*4
        r=closeout(q,OPTIONS[1])
        for k in ('short','long'):
            self.assertTrue(r[k]['triggered'])
            self.assertTrue(r[k]['over'])
            self.assertEqual(r[k]['index'],3)
        self.assertEqual(r['advantage'],0)
    def test_final_gap(self):
        q=fixture(100);q[-1]=(60*Q,)*4
        r=closeout(q,OPTIONS[1])
        self.assertFalse(r['long']['triggered'])
        self.assertTrue(r['long']['over'])
    def test_late_trigger(self):
        q=fixture(100);q[4]=(100*Q,)*2+(70*Q,71*Q)
        r=closeout(q,OPTIONS[1])
        self.assertFalse(r['short']['triggered'])
        self.assertTrue(r['long']['triggered'])
        self.assertEqual(r['long']['index'],5)
    def test_bounds(self):
        a=feasible(61*Q,P,50000)
        self.assertTrue(all(a.values()))
        self.assertFalse(feasible(80*Q,P,50000)['minimum'])
        self.assertFalse(feasible(62*Q,P,50000)['principal'])
        self.assertFalse(feasible(61*Q,680000,50000)['immediate'])
        self.assertFalse(feasible(61*Q,590000,50000)['stop'])
        self.assertFalse(feasible(800*Q,P,50000)['reserve'])
    def test_reference(self):
        self.assertEqual(momentum(11,10,9),'rising')
        self.assertEqual(momentum(7,10,9),'falling')
        self.assertEqual(momentum(9,10,9),'mixed')
        self.assertEqual(momentum(7,10,None),'unknown')
        seq=[fixture(j+56,288)for j in range(9)]
        self.assertEqual(day(0,seq)['direction'],'unknown')
        self.assertEqual(day(7,seq)['direction'],'rising')
        seq[7][27]=None
        self.assertEqual(day(7,seq)['direction'],'unknown')
        self.assertTrue(day(7,seq)['valid'])
    def test_gap_dates(self):
        for j in (28,32,74,199,200):
            q=fixture(length=288);q[j]=None
            r=day(0,[q])
            self.assertFalse(r['valid']);self.assertNotIn('cases',r)
            self.assertEqual(block([r])['valid'],0)
    def test_zero_coverage(self):
        d=stats([])
        self.assertIsNone(d['mean'])
        self.assertIsNone(d['worst'])
        self.assertIsNone(stats([4])['without_best'])
        self.assertEqual(stats([1,-2,5,0])['without_best'],'-1/3')
    def test_resample(self):
        cases=[(i,-2*i)if i%3 else None for i in range(101)]
        r=resample(cases,400);v=resample(cases,400)
        self.assertEqual(r,v)
        self.assertEqual(r['blocks'],14);self.assertEqual(r['last'],3)
        self.assertGreater(F(r['long'][0]),0)
        self.assertLess(F(r['gap'][2]),0)
        self.assertEqual(resample([(21,-10)]*14,80)['long'],['21']*3)
    def test_timestamps(self):
        for stamp,rate in [(1727740800,10**3),(1735689600,10**6)]:
            rec=[str(stamp*rate),'100','101','99','100.5','12.5',str((stamp+300)*rate-1),'1250','7','3','300','0']
            self.assertEqual(extract(rec,stamp),(100*Q,101*Q,99*Q,10050000000))
            self.assertRaises(ValueError,extract,rec,stamp-300)
            rec[6]='0'
            self.assertRaises(ValueError,extract,rec,stamp)
    def test_sessions(self):
        q=fixture(100,288);q[199]=(102*Q,)*4;q[200]=(90*Q,)*4
        x=assembled(q)
        self.assertEqual(len(x),78)
        self.assertEqual(x[43]['c'],102*Q)
        self.assertEqual(x[44]['o'],90*Q)
        self.assertEqual(realized([('A',x)],1)['green'],0)
        self.assertEqual(realized([('A',x)],43)['green'],1)
        q[233]=None;self.assertIsNone(assembled(q))
    def test_same_cell_stop(self):
        q=fixture(100,288);q[28]=(100*Q,120*Q,80*Q,109*Q)
        v=realized([('A',assembled(q))],1)
        self.assertEqual(v['stop'],1);self.assertEqual(v['target'],0)
    def test_truncated_precision(self):
        self.assertEqual(mark('210.12345678'),21012345678)
        for n in ('0','-1','0.000000009','nan','1e10',''):
            self.assertRaises(ValueError,mark,n)
if __name__=='__main__':unittest.main()
