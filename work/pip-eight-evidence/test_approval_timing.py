import approval_timing as a
import unittest
class Notices(unittest.TestCase):
    def test_both_directions(self):
        x=a.count([10,79],[(14,'buy'),(85,'sale')],125)
        self.assertEqual((x['buy'],x['sale'],x['unclear']),(1,1,0))
    def test_market_messages(self):
        cases=[(3,'market'),(47,'initial_stop'),(93,'recovery')]
        report=a.count([1,40,89],cases,130)
        self.assertEqual([report[k]for k in ('market','initial_stop','recovery')],[1,1,1])
    def test_duplicate(self):
        x=a.count([10,15],[(21,'sale')],105)
        self.assertEqual(x['unclear'],2)
        self.assertEqual(a.count([10],[(20,'buy'),(21,'submission')],105)['unclear'],1)
    def test_boundary(self):
        self.assertEqual(a.count([10],[(40,'sale')],40)['sale'],1)
        self.assertEqual(a.count([10],[(41,'buy')],55)['none'],1)
        self.assertEqual(a.count([10],[(9,'buy')],23)['waiting'],1)
        self.assertEqual(a.count([2],[(3,'submission')],10)['submission'],1)
    def test_only_known(self):
        with self.assertRaises(ValueError):a.count([20,10],[],33)
        with self.assertRaises(ValueError):a.count([10],[(15,'invalid')],99)

