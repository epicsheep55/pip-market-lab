import unittest
import geometry as g
class Opening(unittest.TestCase):
    def test_full(self):
        d=g.build();v=d['ext']['two']['50000']
        self.assertEqual((v['minimum'],v['maximum']),(707926,703662))
        self.assertFalse(any(x['can_fit']for x in v['slots']))
        self.assertTrue(d['spl']['two']['50000']['slots'][2]['can_fit'])
    def test_restrictions(self):
        for program,rows in g.build().items():
            for accounts,vs in rows.items():
                self.assertEqual(len({y['maximum']for y in vs.values()}),1)
                for cost,y in vs.items():
                    for x in y['slots']:
                        self.assertEqual(y['minimum']<=x['principal']<=y['maximum'],x['can_fit'])
                        self.assertLessEqual(x['principal'],x['requested'])
                        self.assertLessEqual(x['principal']/1e6+y['reserved'],.8+1e-12)
    def test_price(self):
        with self.assertRaises(ValueError):g.values('ext','two',50000,'77')
        with self.assertRaises(ValueError):g.values('ext','both',50000)
        with self.assertRaises(ValueError):g.values('ext','existing',0)
if __name__=='__main__':unittest.main()

