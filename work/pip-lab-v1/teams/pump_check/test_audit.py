"""Synthetic observations. No file rows consumed."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit as a
import unittest


def trade(side="buy"):
    return a.Trade(1,2,1,0,"pumpswap",False,"base","pool",True,False,True,side,"base",a.WSOL_BASE,100,3,False)


def detail(typ="buy"):
    return a.Details(2,1,0,"pumpswap",typ,0,100,100,1100,1000,0,100,1,100,1,100,1,100,1,101,104)


class Synthetic(unittest.TestCase):
    def test_quote_orientation(self):
        t,d=trade(),detail()
        self.assertEqual(a.eligible(t,d),"eligible")
        self.assertEqual(a.eligible(t._replace(pool_quote_mint="other"),d),"other_quote")
        self.assertEqual(a.eligible(t._replace(pool_base_mint="other"),d),"mismatched_base")
        self.assertEqual(a.eligible(t,d._replace(r3_exact=-1000)),"nonpositive_virtual_adjusted")
        self.assertEqual(a.eligible(t,d._replace(r3_exact=-1)),"eligible")

    def test_exact_out(self):
        z=a.Examine()
        z.row(trade(),detail())
        stats=z.arithmetic["exact_out"]
        self.assertEqual(stats["quote_minus_curve_integer_zero"],1)
        self.assertEqual(stats["user_minus_reported_sum_zero"],1)
        self.assertEqual(stats["without_cashback_errors"],1)
        z.row(trade("sell"),detail("sell")._replace(r1_exact=1000,r2_exact=1101,quote_with_lp_fee=99,user_quote_amount=96))
        self.assertEqual(z.states["all"]["any_mismatch"],0)
        self.assertEqual(z.arithmetic["sell"]["user_minus_reported_sum_zero"],1)

    def test_exact_in(self):
        z=a.Examine()
        for residual in (0,1,2):
            t=trade()
            d=detail("buy_exact_quote_in")._replace(quote_amount_exact=104+residual,user_quote_amount=100)
            z.row(t,d)
        r=z.arithmetic["exact_in"]
        self.assertEqual((r["spend_minus_components_zero"],r["spend_minus_components_plus_one"],
                          r["spend_beyond_publisher_tolerance"]),(1,1,1))
        self.assertEqual(r["token_ne_direct_floor"],0)
        self.assertEqual(a.category(t,d._replace(instruction="multi_hop_swap")),"route_exact_in")
        self.assertEqual(a.category(trade("sell"),d._replace(instruction="multi_hop_swap")),"route_sell")

    def test_int_precision(self):
        k=2**76+1
        self.assertEqual(a.ceildiv(k*10+1,10),k+1)
        c=a.Counter()
        a.rates_check(c,"fee",1,1,1)
        self.assertEqual(c["fee_not_ceil"],0)
        self.assertEqual(c["fee_not_floor"],1)

    def test_transaction(self):
        t,d=trade(),detail()
        v=a.Group(t)
        n=a.defaultdict(a.Counter)
        v.add(t,d,True)
        v.add(t._replace(seq=1),d._replace(event_n=1),True)
        v.finish(n,a.defaultdict(a.Counter),a.defaultdict(a.Counter))
        self.assertEqual((n["all"]["network_once"],n["all"]["fee_excess"],n["all"]["tips_once_known"]),(100,100,3))
        q=a.Group(t)
        q.add(t,d,True)
        q.add(t._replace(venue="curve",fee_lamports=5),d,False)
        q.finish(n,a.defaultdict(a.Counter),a.defaultdict(a.Counter))
        self.assertEqual(n["mixed_landed"]["conflicting_fees"],1)
        self.assertEqual(n["mixed_landed"]["unknown_fee_transactions"],1)

if __name__=="__main__":unittest.main(verbosity=2)
