import unittest
from quote_note import breakdown,extend

class PriceReporting(unittest.TestCase):
    def setUp(self):
        self.features=dict(principal=590000,saved=200,policies=dict(shared=dict(
           principal=590000,setup=.048,basis=.64,fee=.003,threshold=.691,accepted=True,cushion=.025)))
        self.buy=dict(status="ok",raw=590000,minimum=223400000,impact=.88,sent=201,received=202)
        self.sale=dict(status="ok",raw=223400000,minimum=578035,impact=.76,sent=203,received=204)
        self.pair=dict(status="ok",buy=self.buy,reverse=self.sale)
    def test_complete(self):
        q=breakdown(self.features,self.pair,205)
        self.assertEqual(q["reverse_usdc"],.578035)
        self.assertEqual(q["buy_impact_pct"],.88)
        self.assertEqual(q["shared_break_even_usdc"],.691)
    def test_no_sale(self):
        q=breakdown(self.features,dict(status="reverse impact",buy=self.buy,reverse={"status":"impact"}),205)
        self.assertIsNone(q["reverse_usdc"])
        self.assertIsNone(q["reverse_impact_pct"])
        self.assertEqual(q["reverse_result"],"impact")
    def test_no_attempt(self):
        q=breakdown(self.features,{},205)
        self.assertIsNone(q["buy_impact_pct"])
        self.assertIsNone(q["reverse_usdc"])
    def test_identity(self):
        for changes in (dict(sale=1,raw=900),dict(impact=1.01),dict(impact=-1),dict(minimum=0),
                        dict(impact=float("nan")),dict(received=230),dict(sent=201)):
            with self.assertRaises(ValueError):
                breakdown(self.features,dict(self.pair,reverse=self.sale|changes),205)
    def test_deposit_math(self):
        self.features["policies"]["shared"]["threshold"]=.619
        with self.assertRaises(ValueError):
            breakdown(self.features,self.pair,205)
    def test_missing(self):
        args=[dict(sampled=True,cycle=112,token="ALT")]
        with self.assertRaises(ValueError):list(extend(args,dict(samples=[])))
    def test_no_zero_imputation(self):
        p=dict(status="buy busy",buy={"status":"busy"})
        r=breakdown(self.features,p,205)
        self.assertEqual(r["buy_result"],"busy")
        self.assertIsNone(r["buy_impact_pct"])
        self.assertIsNone(r["reverse_result"])
if __name__=="__main__":unittest.main()
