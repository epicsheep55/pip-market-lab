"""Offline checks for the reported prices of rejected alternatives."""
import unittest
from types import SimpleNamespace
from rejected_prices import endpoint
from strategy import market_key

class FollowTests(unittest.TestCase):
    def setUp(self):
        self.r=dict(mint="name",pair="pair",quote_mint="quote",dex_id="dex",at=631.,price=10.)
        self.data={k:dict(c=11. if k<1500 else 19.,v=123)for k in range(600,1560,60)}
        self.cases=[(1600,self.data)]
        self.observations=SimpleNamespace(by={market_key(self.r):self.cases})

    def result(self,stamp=2000):
        return endpoint(self.r,15,self.observations,stamp)

    def test_closed_minutes_only(self):
        self.assertEqual(self.result(),dict(state="observed",at=1500,reported=1600,end=11.,missing=0,pct=10.))
        self.assertEqual(self.result(1530),dict(state="pending"))
        self.assertEqual(self.result(1595),dict(state="missing"))

    def test_conflicting_prices(self):
        self.cases.append((1800,{1440:dict(c=12.,v=111)}))
        self.assertEqual(self.result(),dict(state="conflict"))
        self.assertEqual(self.result(1775)["pct"],10.)

    def test_exact_timestamp(self):
        self.data.pop(1440)
        self.assertEqual(self.result(),dict(state="missing"))

    def test_no_trade_and_unknown_market(self):
        self.data[1440]["v"]=0
        self.assertEqual(self.result(),dict(state="missing"))
        self.data[1440]["v"]=12
        self.r["pair"]="different"
        self.assertEqual(self.result(),dict(state="missing"))

    def test_gaps_never_disappear(self):
        del self.data[960]
        self.assertEqual(self.result()["missing"],1)
        self.assertEqual(self.result()["pct"],10.)
