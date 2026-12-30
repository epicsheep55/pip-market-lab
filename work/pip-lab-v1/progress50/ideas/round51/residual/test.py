"""Only invented records. No result, market or nomination files are loaded."""
from datetime import datetime, timedelta, UTC
from decimal import Decimal as D
from fractions import Fraction as Q
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from attribute51 import compare, effect, overlap


def stamp(h):
    return (datetime(2026, 8, 1, tzinfo=UTC)+timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ")


def ledger(lag, decisions):
    sales, reviews = {}, {}
    cash = D(8)
    for h, s, spec in decisions:
        t = stamp(h)
        reviews[t] = dict(status=spec if isinstance(spec, str) else "bought", symbol=s)
        if isinstance(spec, str):
            continue
        units, gross, cost, length = spec
        net = D(gross)-D(cost)
        cash += net
        sales[t] = dict(decision=t, symbol=s, units=str(units), gross=gross, net=net,
                        debit=".50", credit=D(".50")+net, settled=cash, cap=".62",
                        buy=D(".499")/units, sell=(D(".501")+net)/units,
                        entry=stamp(h+lag), exit=stamp(h+lag+length),
                        reason="time" if length == 24 else "stop")
    return sales, reviews


def bridge(a, b):
    old, before = ledger(1, a)
    new, after = ledger(2, b)
    return compare(old, new, before, after)


class Reconcile(unittest.TestCase):
    def test_signed_components(self):
        result, coins, exits = bridge([(0,"ZEC",(3,".06",".003",24))],
                                      [(0,"ZEC",(2,".07",".005",24))])
        self.assertEqual(result[:8], [1,0,0,1,Q(".045"),Q("-.035"),Q("-.002"),Q(".008")])
        self.assertEqual(coins["ZEC"][10], Q(".008"))
        self.assertEqual(exits["time","time"][0], 1)
        self.assertEqual(exits["stop","time"][0], 0)

    def test_repeating_fractions(self):
        result = bridge([(0,"ETH",(3,".01",".004",24))],
                        [(0,"ETH",(7,".01",".004",24))])[0]
        self.assertEqual(result[4:8], [Q(-1,175), Q(1,175), 0, 0])

    def test_both_stop_changes(self):
        a = [(0,"ETH",(2,"-.08",".004",3)), (30,"ZEC",(2,".03",".004",24))]
        b = [(0,"ETH",(2,".01",".004",24)), (30,"ZEC",(2,"-.08",".004",23))]
        result, _, exits = bridge(a,b)
        self.assertEqual(exits["stop","time"][7], Q(".09"))
        self.assertEqual(exits["time","stop"][7], Q("-.11"))
        self.assertEqual(result[10], Q("-.02"))

    def test_stop_timestamp(self):
        a = [(0,"ZEC",(2,"-.08",".004",3)), (30,"SOL",(2,"-.08",".004",2))]
        b = [(0,"ZEC",(2,"-.08",".004",2)), (30,"SOL",(2,"-.08",".004",2))]
        result, _, exits = bridge(a,b)
        self.assertEqual(exits["stop","stop"][0], 2)
        self.assertEqual(result[-1], 1)

    def test_lost_and_added(self):
        a = [(0,"BTC",(1,"-.01",".003",24)), (6,"SOL","busy")]
        b = [(0,"BTC","open"), (6,"SOL",(1,".03",".005",24))]
        result, _, exits = bridge(a,b)
        self.assertEqual(result[8:11], [Q(".013"),Q(".025"),Q(".038")])
        self.assertEqual(result[4:8], [0]*4)
        self.assertEqual(exits["absent","time"][2], 1)
        self.assertEqual(exits["time","absent"][1], 1)

    def test_empty_and_repeated(self):
        self.assertTrue(all(v == 0 for v in bridge([],[])[0]))
        same = (0,"SOL",(1,".03",".005",24))
        full = ledger(2,[(-30,"BNB",(2,".04",".003",24)), same])[0]
        recent = ledger(2,[same])[0]
        self.assertEqual(overlap(full,recent), [2,1,1,0,0,2,Q(".025")])

    def test_no_coin_switch(self):
        a = ledger(1, [(0,"ETH",(1,".04",".003",24))])[0][stamp(0)]
        b = dict(a, symbol="ZEC")
        with self.assertRaises(AssertionError):
            effect(a,b)

    def test_shift_must_be_one_hour(self):
        book, reviews = ledger(1, [(0,"ETH",(1,".04",".003",24))])
        with self.assertRaises(AssertionError):
            compare(book, book, reviews, reviews)


if __name__ == "__main__":
    unittest.main(verbosity=2)
