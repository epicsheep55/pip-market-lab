import unittest
from test_compare import bank
from verify_ranges import trace,compare
from copy import deepcopy
class Chain(unittest.TestCase):
    def setUp(self):
        s=compare.review(bank(),bank('1b'))
        self.report=dict(windows=[s],counts=s['counts'])
        self.rows=s['rows']
    def test_duplicates(self):
        counted=trace(self.report)
        self.assertEqual(counted['largest'],3)
        self.assertEqual((counted['on_paths'],counted['unique'],counted['reused']),(18,14,4))
    def test_lot(self):
        self.rows[1]['expanded']['sell']['legs'][0]['gross']+=1
        self.assertRaises(ValueError,trace,self.report)
    def test_hop(self):
        self.rows[1]['expanded']['buy']['legs'][1]['gross']+=1
        self.assertRaises(ValueError,trace,self.report)
    def test_same_input(self):
        self.rows[1]['expanded']['buy']['legs'][0]['net']+=1
        self.assertRaises(ValueError,trace,self.report)
    def test_duplicate_asset(self):
        self.rows[-1]=deepcopy(self.rows[1])
        self.assertRaises(ValueError,trace,self.report)
    def test_coin(self):
        self.rows[1]['expanded']['sell']['legs'][0]['src']='USDC'
        self.assertRaises(ValueError,trace,self.report)
if __name__=='__main__':unittest.main()