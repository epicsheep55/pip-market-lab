from pathlib import Path
from decimal import Decimal as D,ROUND_CEILING
import unittest,sys,itertools
sys.path.insert(0,str(Path(__file__).parent))
from dated import held,revalue

class TestCases(unittest.TestCase):
    def test_late(self):
        self.assertEqual(held('target_bridge',True,105280000,2575),160219)
        self.assertEqual(held('target_bridge',True,105280000,5080),316081)
        self.assertEqual(274898-held('target_bridge',True,105280000,5080),-41183)

    def test_all_widths(self):
        for rate,p,style,m in itertools.product((5080,2575),(1,100000000,104220000,105280000),('reuse','target','target_bridge'),(False,True)):
            widths=[]if style=='reuse'else[170 if m else 165]+([165]if style=='target_bridge'else[])
            expected=sum((D(rate)*(128+w)*p/D(10**9)).to_integral_value(rounding=ROUND_CEILING)for w in widths)
            self.assertEqual(held(style,m,p,rate),expected)

    def item(self):
        return dict(fees=10000,passive=57,opening='priced',quantity=4,reserve=790000,locked=160000,
           budget=True,closing='priced',result='priced',spendable=10000,economic=170000,
           returned=800000,zero_spendable=-790000,zero_economic=-630000)

    def test_ceiling(self):
        before=self.item()
        same=revalue(before,620000,160000,160000)
        self.assertEqual(same,before)
        at=revalue(before,620000,160000,170000)
        self.assertTrue(at['budget'])
        self.assertEqual(at['spendable'],0)
        above=revalue(before,620000,160000,170001)
        self.assertFalse(above['budget'])
        self.assertEqual(above['result'],'capacity')
        self.assertNotIn('returned',above)
        self.assertNotIn('spendable',above)
        self.assertEqual(before,self.item())

    def test_no_price(self):
        before={k:v for k,v in self.item().items() if k not in ('returned','economic','spendable')}
        before.update(result='unpriced',closing='absent')
        same=revalue(before,620000,160000,165000)
        self.assertEqual(same['result'],'unpriced')
        self.assertNotIn('spendable',same)
        self.assertEqual(same['zero_spendable'],-795000)
        self.assertEqual(revalue(before,620000,160000,320000)['result'],'capacity')
        before.update(opening='absent',result='unavailable')
        self.assertEqual(revalue(before,620000,160000,320000)['result'],'unavailable')

    def test_closed(self):
        with self.assertRaises(ValueError):held('reuse',False,105000000,5081)
        with self.assertRaises(ValueError):held('target',1,105000000,5080)
        with self.assertRaises(ValueError):revalue(self.item(),620000,159999,170000)
        with self.assertRaises(ValueError):revalue(self.item(),620000,160000,100000)
        with self.assertRaises(ValueError):revalue(self.item(),600000,160000,160000)
if __name__=='__main__':unittest.main()
