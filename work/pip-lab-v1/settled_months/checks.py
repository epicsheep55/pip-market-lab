"""Analytical and edge checks on generated ledgers only."""
import runpy,unittest
from datetime import datetime,timezone
from pathlib import Path
m=runpy.run_path(str(Path(__file__).resolve().with_name('measure.py')))
def point(month,day,hour):
    return int(datetime(2024,month,day,hour,tzinfo=timezone.utc).timestamp())
def example():
    move=dict(entry=point(4,30,22),exit=point(5,1,2),symbol='JUPUSDT',reason='stop',entry_price=500,exit_price=250,
              gross=30690700000,deposit=m['SETUP'],debit=m['SETUP']+m['PRINCIPAL']+m['FEE'])
    move['net']=move['gross']-m['FEE']-move['debit']
    return dict(bought=1,sold=1,funding_gates={'missing_fill':0},trades=[move],status='resolved',net=move['net'],
                cash=m['START']+move['net'],closing=m['START']+move['net'],fees=m['FEE']*2,deposits=m['SETUP'])
class Cases(unittest.TestCase):
    def test_months(self):
        self.assertEqual(len(m['MONTHS']),32)
        self.assertEqual(m['SETS']['second'][0],(2025,8))
    def test_pair(self):
        s=m['single']([5,4,-9,3,5]+[0]*11)
        self.assertEqual((s['actual'],s['without_top'],s['without_two']),(8,3,-1))
        self.assertEqual(s['erasers'],0)
    def test_exclude(self):
        s=m['single']([10,-7,4]+[0]*13)
        self.assertEqual((s['actual'],s['without_top'],s['without_two'],s['erasers']),(7,-3,3,1))
        v=m['single']([-1,-1]*8)
        self.assertEqual((v['erasers'],v['without_two']), (0,-16))
    def test_compared_together(self):
        a=[3,-3,6,-8,0,0,9,-3]*2
        v=m['compare'](a[:],a[:])
        self.assertEqual(v['difference']['replay_signs']['zero'],10000)
        self.assertEqual(v['both'],0)
        self.assertEqual(v['recovery'],v['continuation'])
    def test_constant_blocks(self):
        v=m['compare']([3,-1]*16,[4,-3]*16)
        self.assertEqual(v['both'],10000)
        self.assertEqual(v['difference']['order_statistics'],[16,16,16])
    def test_month_paid(self):
        v=example()
        days=m['by_month'](v,m['MONTHS'],50)
        self.assertEqual(days[0],0)
        self.assertEqual(days[1],v['net'])
        self.assertEqual(sum(days),v['net'])
    def test_malformed(self):
        for k,z in [('exit',point(5,3,1)),('net',True),('deposit',0),('entry_price',499),('entry_price',True),('symbol','other')]:
            v=example()
            v['trades'][0][k]=z
            self.assertRaises(ValueError,m['by_month'],v,m['MONTHS'],50)
        self.assertRaises(ValueError,m['by_month'],example(),m['MONTHS'],150)
    def test_missing(self):
        v=example();v['funding_gates']['missing_fill']=1
        self.assertIsNone(m['by_month'](v,m['MONTHS'],50))
        v=example();v.update(status='unresolved',sold=0,net=None,closing=None)
        self.assertIsNone(m['by_month'](v,m['MONTHS'],50))
        self.assertFalse(m['compare'](None,[0]*32)['available'])
if __name__=='__main__':unittest.main()
