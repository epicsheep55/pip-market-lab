import random, unittest
from fractions import Fraction as Q
from preview_band_lab import feasible

class BandLab(unittest.TestCase):
    def test_can_rule_out_two_unpriced_bands_without_guessing_mint_scale(self):
        self.assertIs(feasible(.001621,820000,512111776,794252),False)
        self.assertIs(feasible(.001609,820000,512833873,794730),False)
        self.assertIs(feasible(.008501,620000,72280158,606932),True)
        self.assertIs(feasible(.0008447,620000,719574869,595340),True)
    def test_any_possible_valid_joint_quote_survives(self):
        rand=random.Random(26)
        ok=0
        for i in range(800):
            scale=10**rand.randint(0,18)
            rate=rand.randint(995,1005)
            price=rand.choice([1,0.00001,.1,140.,.000001,70.7,1.125])
            e=rand.randint(420000,820000)
            mark=Q(str(price))*10**6
            qty=int(e*Q(rate,1000)*scale/mark*Q(rand.randint(971,1029),1000))
            back=int(qty*mark/scale*Q(1000,rate)*Q(rand.randint(971,1029),1000))
            if not 0<qty<2**64 or not 0<back<2**64:continue
            if e*Q(rate,1000)*scale*Q(97,100)>qty*mark:continue
            if qty*mark*Q(97,100)>back*Q(rate,1000)*scale:continue
            ok+=1
            self.assertTrue(feasible(price,e,qty,back))
        self.assertGreater(ok,490)
    def test_inconclusive_for_bad_input(self):
        for price in (False,None,float('nan'),float('inf'),-1,0):
            self.assertIsNone(feasible(price,42,42,42))
        for qty in (True, None, .01,0,-1,2**64):
            self.assertIsNone(feasible(1,42,qty,42))
    def test_exact_edge_rate_remains_possible(self):
        # At 0.995 per USDC, 965150 minimum token units for one USDC
        # is precisely the buy floor with a one-dollar token.
        self.assertTrue(feasible(1.,1000000,965150,960000))
        self.assertFalse(feasible(1.,1000000,965149,960000))

