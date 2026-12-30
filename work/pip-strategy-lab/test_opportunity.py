import unittest
from records import ROOT,load
from opportunity import walk,study,endpoint,ledger_partition,table_rows
from publish_tables import table
from opportunity_note import report

def b(low=99,high=101,close=100):
    return dict(l=low,h=high,c=close)
def trusted():
    return dict(room=True,at=612,price=100,expected=1,sale_base=.97,fee=.005,debit=1.1,locked=.09)
class Timed(unittest.TestCase):
    def test_exclude_partial(self):
        t=walk(trusted(),{600:b(95,1000,900),660:b(),720:b()},3)
        self.assertEqual(t['closes'],2)
        self.assertEqual(t["green"],0)
        self.assertLess(t["high"],0)
        self.assertEqual(t["end_seconds"],108)
    def test_gap(self):
        r=walk(trusted(),{600:b(),720:b(100,300,260)},3)
        self.assertEqual(r["state"],"gap")
        self.assertEqual(r["green"],0)
        self.assertIsNone(r["best"])
    def test_stop_before_high(self):
        r=walk(trusted(),{600:b(),660:b(92,150,145),720:b(102,180,160)},3)
        self.assertEqual(r["state"],"stopped")
        self.assertEqual(r["green"],0)
        self.assertTrue(r["ambiguous"])
    def test_stops_inside_open(self):
        r=walk(trusted(),{600:b(72,150,130),660:b(105,300,290)},2)
        self.assertEqual(r,{"state":"uncertain start"})
    def test_no_free_setup(self):
        r=walk(trusted(),{600:b(),660:b(101,112,111)},2)
        self.assertEqual((r["green"],r["exclude"]),(0,1))
    def test_positive(self):
        r=walk(trusted(),{600:b(),660:b(102,136,120)},2)
        self.assertEqual(r["green"],1)
        self.assertAlmostEqual(r["best"],.97*1.2-1.1-.005)
    def test_block(self):
        self.assertEqual(walk(dict(trusted(),room=False),{}),dict(state="blocked"))

class Opportunity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=load(ROOT/'reportdata.json')
        cls.result=study(cls.data)
    def test_funnel(self):
        z=self.result["partitions"]["total"]
        self.assertEqual(z["total"],sum(z[k] for k in ("risk","other_required","ceiling","other","testable")))
        self.assertLessEqual(z["testable"],z["possible"])
        self.assertEqual(z["testable"],len(self.data['design']['cases']))
    def test_bound(self):
        for h,z in self.result["outcomes"].items():
            for p,t in z["profiles"].items():
                self.assertLessEqual(t['known'],t['financial'])
                self.assertLessEqual(t['path']['n'],t['known'])
                self.assertLessEqual(t['end']['positive'],t['optimistic']['positive'])
                self.assertLessEqual(t['end']['positive'],t['released']['positive'])
                self.assertLessEqual(t['windows'],t["end"]['positive'])
    def test_rows(self):
        z=list(table_rows(self.data))
        self.assertEqual(len(z),len(self.data["design"]["cases"])*5*6)
        self.assertTrue(table(z))
        self.assertIn("Minute-checks.csv",report(self.data,self.result))
        self.assertTrue(all(10<=r["possible_max"]<=12 for r in z))
    def test_missing_is_unknown(self):
        r=dict(rough={"5":{"net":None}},profile={"8.00":{"room":True}},cases={"8.00":{"5":{}}})
        self.assertEqual(endpoint(r,"8.00",5),dict(state="no endpoint"))
if __name__=="__main__":unittest.main()
