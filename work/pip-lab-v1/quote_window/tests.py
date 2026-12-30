from pathlib import Path
import unittest,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import limits as t
class Check(unittest.TestCase):
    def test_timing(self):
        self.assertEqual(t.state(0,10000,250,0),'inside')
        self.assertEqual(t.state(0,10000,250,1),'lost_during')
        self.assertEqual(t.state(0,10000,251,0),'lost_before')
        self.assertEqual(t.state(9000,0,875,125),'inside')
        self.assertEqual(t.state(9000,0,875,126),'lost_during')
        self.assertEqual(t.state(0,0,750,750),'inside')
        self.assertEqual(t.state(0,0,751,750),'outside')
        self.assertEqual(t.state(0,0,749,751),'outside')
    def test_invalid(self):
        for case in ((True,1,250,0),(0.01,0,250,0),(0,1,249,0),(0,10001,250,0),(0,0,250,-1)):
            with self.assertRaises(ValueError):t.state(*case)
    def test_order(self):
        self.assertEqual(t.protective(dated=-12000),'assumptions_only')
        self.assertEqual(t.protective(dated=-12001),'mark_time')
        self.assertEqual(t.protective(dated=True),'mark_time')
        self.assertEqual(t.protective(approval=1),'invalid')
        self.assertEqual(t.protective(route_clock=False),'unknown_route_age')
        self.assertEqual(t.protective(delay=501,at=1500),'assumptions_only')
        self.assertEqual(t.protective(delay=501,at=1501),'time')
    def test_prices(self):
        for px in [9699,10301]:
            self.assertEqual(t.protective(observed=px),'price')
        for px in [9700,10300]:
            self.assertEqual(t.protective(observed=px),'assumptions_only')
        self.assertEqual(t.protective(observed=10100,depth=20001),'pool')
    def test_contrast(self):
        a,b=t.timeline()
        self.assertEqual([a[x]for x in ('decision','notice','market_stamp','assessment')],[b[x]for x in ('decision','notice','market_stamp','assessment')])
        self.assertNotEqual(a['possible_time_only'],b['possible_time_only'])
        self.assertNotEqual(a['gap'],b['gap'])
        self.assertEqual(len(t.examples()),16)
    def test_steps(self):
        self.assertEqual(t.within_count(250),110)
        self.assertEqual(t.within_count(251),100)
        self.assertEqual(t.within_count(1001),90)
        self.assertEqual(t.within_count(1251),81)
if __name__=='__main__':unittest.main()
