import unittest
import storage_case as s
class Costs(unittest.TestCase):
    def test_actual(self):
        a=s.thresholds(620000,595340,767350,True)
        self.assertEqual([round(100*a[k],2) for k in s.KEYS],[5.17,6.20,7.27,20.84])
    def test_direct(self):
        a=s.thresholds(420000,405324,767350,False)
        b=s.thresholds(420000,405324,767350,True)
        self.assertEqual(a['existing'],b['existing'])
        for k in ('full_return','adverse','retained'):self.assertLess(a[k],b[k])
    def test_missing(self):
        with self.assertRaises(ValueError):s.thresholds(620000,0,767350,True)

