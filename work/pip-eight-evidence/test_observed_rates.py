import unittest
import observed_rates as r
class FreshPrice(unittest.TestCase):
    def test_apples(self):
        self.assertEqual(r.cases('61.29'),r.g.build())
        x=r.cases('60.85')['ext']['two']['50000']
        self.assertEqual((x['minimum'],x['maximum']),(702844,704354))
        self.assertEqual([v['can_fit']for v in x['slots']],[False,False,True])
    def test_threshold(self):
        self.assertIsNone(r.cases('75.25'))
        self.assertIsNotNone(r.cases('75.24'))
        for v in (0,-1,float('inf')):
            with self.assertRaises(ValueError):r.cases(v)
    def test_first_price(self):
        x=r.report()[0];self.assertEqual(x['index'],0)
        self.assertEqual(x['rate'],60.85)
        self.assertEqual(x['bounds']['ext']['two']['50000']['gap'],0)
if __name__=='__main__':unittest.main()

