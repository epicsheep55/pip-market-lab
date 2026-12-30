"""Synthetic paths, price boundaries and causal selection checks."""
from pathlib import Path
import unittest
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from simulate import (H,Bar,P,START,channel,signals,POLICIES,Policy,passive,price,run,parse,FIRST,
                      keep,sha,HERE)

U=1000000
def bar(v=U):
    return Bar(v,v,v,v)

def try_path(s,rule='hold',end=120,marker=None,policy='standard',data=None):
    if data is None:data={'Z':s}
    m=POLICIES[policy]
    if marker is None:
        marker={(k,d):(d==0,False)for k in data for d in range(0,end,6)}
    bench={k:passive(q,m,0,end)for k,q in data.items()}
    return run(data,marker,rule,m,0,end,tuple(data),bench)

class Check(unittest.TestCase):
    def setUp(self):
        self.s={t:bar()for t in range(-126,121)}
    def test_opening_costs(self):
        p=POLICIES['standard']
        self.assertEqual(p.test(False,START),(667301,None))
        self.assertEqual(p.test(True,START),(621260,None))
        self.assertEqual(p.test(False,6673010),(667301,None))
        self.assertEqual(p.test(False,6673009),(667301,'cash'))
        self.assertEqual(p.sale(926118,U),567205)
        self.assertEqual(p.sale(926119,U),567206)
        self.assertEqual(p.sale(862363,U),528071)
        self.assertEqual(Policy(0,0,120000).test(False,START)[1],'stop')
        self.assertEqual(Policy(300,0,0).test(True,START)[1],'immediate')
    def test_no_current_bar(self):
        self.assertFalse(channel(self.s,0,120))
        self.s[-1]=bar(U+1)
        self.s[-6]=bar(U+3)
        self.assertTrue(channel(self.s,0,120))
        self.s[-7]=bar(U+1)
        self.assertFalse(channel(self.s,0,120))
        self.s[-7]=bar(U)
        self.s[0]=bar(U*10)
        self.assertTrue(channel(self.s,0,120))
        del self.s[-4]
        self.assertIsNone(channel(self.s,0,120))
    def test_channel_low(self):
        self.assertFalse(channel(self.s,0,60))
        self.s[-1]=bar(U-1)
        self.s[-3]=bar(U-2)
        self.assertTrue(channel(self.s,0,60))
        self.s[-66]=bar(U-1)
        self.assertFalse(channel(self.s,0,60))
        del self.s[-66]
        self.assertIsNone(channel(self.s,0,60))
    def test_late_and_terminal(self):
        self.assertEqual(try_path(self.s,'hold',96)[0]['sales'],0)
        a=try_path(self.s,'hold')[0]['ledger']
        self.assertEqual(a[0][1:5],[0,H,97*H,'hold'])
        b=try_path(self.s,'channel')[0]['ledger']
        self.assertEqual(b[0][1:5],[0,H,119*H,'end'])
        self.s[118]=bar(800000)
        self.assertEqual(try_path(self.s,'channel')[0]['ledger'][0][4],'stop')
    def test_choose_once(self):
        a=dict(self.s)
        del a[1]
        y,z=try_path(self.s,data={'Z':self.s,'A':a})
        self.assertEqual(z['counts']['cancelled'],1)
        self.assertEqual(y['cash'],START)
        self.assertEqual(y['ledger'],[])
        self.assertIsNone(y['passive']['A'])
        self.assertEqual(y['fees'],0)
    def test_tie(self):
        self.s[1]=Bar(U,U,862363,U)
        y=try_path(self.s,policy='existing')[0]
        self.assertEqual(y['ledger'][0][3:],[2*H,'stop',621260,528071,-93189])
        self.s[1]=Bar(U,U,926119,U)
        self.assertEqual(try_path(self.s)[0]['stops'],0)
        self.s[1]=Bar(U,U,926118,U)
        self.assertEqual(try_path(self.s)[0]['stops'],1)
    def test_adverse_sale(self):
        self.s[96]=bar(800000)
        self.s[97]=bar(1200000)
        a=try_path(self.s)[0]['ledger'][0]
        self.assertEqual(a[3:5],[97*H,'stop'])
        self.assertEqual(a[-1],-177509)
        self.s[97]=bar(700000)
        b=try_path(self.s)[0]['ledger'][0]
        self.assertLess(b[-1],a[-1])
    def test_ordinary_sale_low_irrelevant(self):
        self.s[97]=Bar(U,U,100,U)
        self.assertEqual(try_path(self.s)[0]['ledger'][0][4],'hold')
    def test_history_gap(self):
        s=self.s
        s[-1]=bar(U+1)
        del s[0]
        a,z=try_path(s,'channel',marker=signals({'Z':s},0,120))
        self.assertTrue(a['unresolved'])
        self.assertIsNone(a['cash'])
        self.assertEqual(a['fees'],1260)
        self.assertEqual(z['spendable'],START-667301)
        s[5]=bar(500000)
        b=try_path(s,'channel',marker=signals({'Z':s},0,120))[0]
        self.assertEqual(b['ledger'][0][3:5],[6*H,'stop'])
        self.assertFalse(b['unresolved'])
    def test_channel_exit(self):
        m={('Z',d):(d==0,d==6)for d in range(0,120,6)}
        self.assertEqual(try_path(self.s,'channel',marker=m)[0]['ledger'][0][3:5],[7*H,'channel'])
        self.s[6]=bar(800000)
        self.assertEqual(try_path(self.s,'channel',marker=m)[0]['ledger'][0][3:5],[7*H,'stop'])
    def test_missing_exit(self):
        for i in (1,2,96,97):
            s=dict(self.s)
            del s[i]
            a,z=try_path(s)
            self.assertEqual(a['unresolved'],i!=1)
            self.assertEqual(a['fees'],0 if i==1 else 1260)
            self.assertIsNone(a['passive']['Z'])
            self.assertEqual(a['cash'],START if i==1 else None)
    def test_busy_exit(self):
        m={('Z',d):(d in (0,6,12),False)for d in range(0,120,6)}
        self.s[5]=bar(800000)
        result=try_path(self.s,'channel',marker=m)[0]
        self.assertEqual([v[1] for v in result['ledger']],[0,12*H])
        self.assertEqual(result['locked'],46041)
        self.assertEqual(result['fees'],5040)
    def test_cash_identity(self):
        for name,c in POLICIES.items():
            for rule in ['hold','channel']:
                result=try_path(self.s,rule,policy=name)[0]
                x=START-P-c.network-c.deposit+c.sale(U,U)
                self.assertEqual(result['cash'],x)
                self.assertEqual(result['passive']['Z'],x)
    def test_format(self):
        self.assertEqual(price('0.12345678'),12345678)
        for s in ['zero','0','3.141592654','4.0e6','1,000','nan']:
            with self.assertRaises(AssertionError):price(s)
        txt='symbol,utc,open,high,low,close\n'
        one='JUPUSDT,'+str(FIRST*H)+',1,2,1,1\n'
        self.assertEqual(len(parse((txt+one).encode())['JUPUSDT']),1)
        for rows in [one*2,one.replace('1,2,1','3,2,1')]:
            with self.assertRaises(AssertionError):parse((txt+rows).encode())

if __name__=='__main__':
    assert __debug__
    outcome=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Check))
    if not outcome.wasSuccessful():raise SystemExit(1)
    print(keep(HERE/'Synthetic.json',dict(tests=outcome.testsRun,
         versions={f:sha((HERE/f).read_bytes())for f in ('simulate.py','challenge.py','Plan.md')}),True))
