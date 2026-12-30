from pathlib import Path
import sys,unittest
from unittest.mock import patch
from types import SimpleNamespace as Obj
sys.path.insert(0,str(Path(__file__).resolve().parent))
import revised as v
class Test(unittest.TestCase):
    def test_normal(self):
        with patch.object(v,'OLD_INTERPRET',return_value='ordinary'):
            self.assertEqual(v.exception(None,None),'ordinary')
    def test_unrelated(self):
        with patch.object(v,'OLD_INTERPRET',side_effect=ValueError('unexpected')),self.assertRaises(ValueError):
            v.exception(None,None)
    def example(self,multi,kind='exact_in',q=6):
        t=Obj(slot=1,idx=2,multi_hop=multi)
        d=Obj(lp_fee_bps=1,protocol_fee_bps=0,creator_fee_bps=0,cashback_bps=0,lp_fee=1,protocol_fee=0,creator_fee=0,
               cashback=0,quote_amount_exact=7,r1_exact=100,r2_exact=11,r3_exact=-5)
        with patch.object(v,'OLD_INTERPRET',side_effect=ValueError('refinement')),patch.object(v.base.prior.past,'decomposition',
           return_value=dict(post=(90,15,-5),off=0,gross=q,tag=kind)),patch.object(v.base.m,'pay',return_value=(5,(1,0,0,0))):
            return v.exception(t,d)
    def test_no_substitution(self):
        item=self.example(True)
        self.assertEqual(item['tag'],'formula')
        self.assertEqual(item['post'],(90,10))
        self.assertEqual(item['prior'],(100,6))
        q=dict(item,tag='none',tx=(2,1))
        self.assertEqual(v.base.prior.observation(item,q),'event_exception')
    def test_no_new_scope(self):
        with self.assertRaises(ValueError):self.example(False)
        with self.assertRaises(ValueError):self.example(True,kind='sale')
        with self.assertRaises(ValueError):self.example(True,q=7)
    def test_binding(self):
        self.assertEqual(v.design()['original'],v.OLD)
        self.assertEqual(v.design()['audit'],v.AUDIT)
if __name__=='__main__':unittest.main()
