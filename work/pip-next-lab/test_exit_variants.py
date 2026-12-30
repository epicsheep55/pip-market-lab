"""Exercise partial sales, adversarial low precedence and a missing bar."""
from exit_variants import *
import unittest
class ModelEdges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw,meta,anchors=data()
        original,_=anchors[0]
        cls.c=Candidate(**original['evidence'])
        cls.p=Plan(**original['plan'])
    def apply(self,moves,stress=False,tiers=True):
        q={(x+1)*S:(1.,2.,lo,close)for x,(lo,close)in enumerate(moves)}
        return model(self.c,self.p,q,0,len(moves)*5,tiers,stress)
    def test_first_hit_when_tied(self):
        self.assertEqual(self.apply([(.70,1.6),(1.,1.)])['legs'],['HARD_STOP'])
    def test_no_optimistic_intra_bar_forecast_or_unverified_sale(self):
        self.assertEqual(self.apply([(.95,1.01),(.93,1.02),(.92,1.03)])['legs'],['time'])
        self.assertIsNone(model(self.c,self.p,{S:(1.,1.,1.,1.)},0,15,True,False))
    def test_both_targets_and_trail(self):
        out=self.apply([(1.,1.33),(1.30,1.57),(1.2,1.41),(1.41,1.5)])
        self.assertEqual(out['legs'],['TAKE_PROFIT_1','TAKE_PROFIT_2','TRAILING_STOP'])
        self.assertEqual(out['finish']-out['start'],900)
    def test_ignores_same_bar_profit_when_time_expires(self):
        self.assertEqual(self.apply([(1.,1.5)])['legs'],['time'])
    def test_both_fees_and_worse_sale_match_frozen_budget(self):
        row=[(1.,1.)]*3
        before=self.apply(row);worse=self.apply(row,True)
        charge,net,_=quoted_costs(self.c,self.p)
        self.assertAlmostEqual(before['net'],float((net-charge)*unit))
        self.assertGreater(before['net'],worse['net'])
if __name__=='__main__':unittest.main()
