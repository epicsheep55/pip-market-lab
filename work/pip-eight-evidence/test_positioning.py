import unittest
from decimal import Decimal as F
import positioning as p, native as n
from native import S,H,D
class Funding(unittest.TestCase):
    def setUp(self):
        self.z={-t*H:(-t*H+4,8,F('-.0001'))for t in (0,8,16)}
        self.q={k:(100.,101.,99.,100.,1600.)for k in range(-8*D,7*D,S)}
        self.q[H-6*H-S]=(98.,99.,97.,98.,1500.)
    def test_before(self):
        self.assertEqual(p.regime(self.z,H),F('-.0003'))
        self.z[H]=(H,8,F('0.90'))
        self.assertEqual(p.regime(self.z,H),F('-.0003'))
    def test_gap(self):
        del self.z[-8*H];self.assertIsNone(p.regime(self.z,H))
    def test_boundary(self):
        self.z[-16*H]=(-16*H,12,F('-.01'));self.assertIsNone(p.regime(self.z,H))
        self.z[-16*H]=(-16*H+300,8,F('-.01'));self.assertIsNone(p.regime(self.z,H))
    def test_rebound(self):
        self.assertEqual(p.calendar(self.q,self.z,0,5*D)[0],[[H],[],[H]])
        self.z[0]=(0,8,F('0.0002'))
        self.assertEqual(p.calendar(self.q,self.z,0,5*D)[0],[[],[H],[H]])
        self.q[H]=(15.,16.,12.,13.,300.)
        self.assertEqual(p.calendar(self.q,self.z,0,5*D)[0],[[],[H],[H]])
        del self.q[-3*D]
        self.assertEqual(p.calendar(self.q,self.z,0,5*D)[0],[[],[],[]])
    def test_four_hour_spacing(self):
        z={-t*H:(-t*H,4,F('0.001'))for t in range(0,24,4)}
        self.assertEqual(p.regime(z,H),F('0.006'))
if __name__=='__main__':unittest.main()

