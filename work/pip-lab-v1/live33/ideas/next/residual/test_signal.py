"""Only invented Decimal tuples. No clock, file feed, orders or account inputs."""
from decimal import Decimal as D, localcontext
from pathlib import Path
from runpy import run_path
import unittest

choose = run_path(str(Path(__file__).with_name("signal.py")))["choose"]
NAMES = "BNB BTC ETH SOL TAO XRP ZEC".split()
BASE = (D(100),) * 7
FLAT = (BASE,) * 168
BLANK = ("", 0)


def episode(winners=(6,), declines=4, rises=7, transition=1):
    """An isolated down hour with known winners and a separate daily breadth endpoint."""
    down = [i for i in range(7) if i not in winners][:declines]
    finish = tuple(D(102 if j < rises else 100) for j in range(7))
    rows = list(FLAT)
    if transition == 24:
        rows[-2] = tuple(v + (1 if j in down else -1 if j in winners else 0)
                         for j, v in enumerate(finish))
    else:
        hit = tuple(D(99 if j in down else 101 if j in winners else 100) for j in range(7))
        rows[-25+transition:-1] = [hit]*(24-transition)
    rows[-1] = finish
    assert len(rows)==168
    return tuple(rows)


class Signal(unittest.TestCase):
    def test_column_order_and_each_of_the_24_transitions(self):
        for i,name in enumerate(NAMES):
            for step in range(1,25):
                self.assertEqual(choose(episode((i,),transition=step)),(name,72))

    def test_flats_declines_tie_and_zero(self):
        self.assertEqual(choose(FLAT), BLANK)
        self.assertEqual(choose(episode(declines=3)), BLANK)
        self.assertEqual(choose(episode(declines=4)), ("ZEC",72))
        self.assertEqual(choose(episode(winners=(5,6))), BLANK)
        self.assertEqual(choose(episode(winners=())), BLANK)
        self.assertEqual(choose(FLAT[:-1]+((D(102),)*7,)), BLANK)

    def test_daily_gate_and_nonrising_winner(self):
        for n in range(4):
            self.assertEqual(choose(episode(rises=n)), BLANK)
        for n in (4,5,6):
            h = episode(rises=n)
            self.assertEqual(h[-1][6],h[-25][6])
            self.assertEqual(choose(h),("ZEC",24))
        self.assertEqual(choose(episode(rises=7)),("ZEC",72))

    def test_multiple_votes_and_strict_unique_maximum(self):
        h = list(episode(winners=(5,6)))
        h[-12:-1] = [(D(98),)*4 + (D(100),D(102),D(101))]*11
        self.assertEqual(choose(tuple(h)),("XRP",72))

    def test_exclude_prior_transition_validate_all_rows(self):
        rows = list(FLAT)
        rows[-26] = (D(101),)*4 + (D(100),D(100),D(99))
        rows[-1] = (D(102),)*7
        self.assertEqual(choose(tuple(rows)),BLANK)
        h = episode()
        self.assertEqual(choose(((D(1234),)*7,)*143+h[-25:]),choose(h))
        for i in (0,71,142,143,167):
            for wrong in (D(0),D("-0"),D("-1"),D("NaN"),D("sNaN"),D("Infinity"),
                          D("-Infinity"),1.0,1,True,None,"100"):
                broken = list(h)
                broken[i] = (wrong,)+broken[i][1:]
                with self.assertRaises(ValueError):
                    choose(tuple(broken))

    def test_shape_is_exact(self):
        for wrong in (None, [], list(FLAT), (), FLAT[1:],FLAT+(BASE,),
                      (list(BASE),)+FLAT[1:], (BASE[:-1],)+FLAT[1:],
                      (BASE+(D(1),),)+FLAT[1:], (None,)+FLAT[1:]):
            with self.assertRaises(ValueError):
                choose(wrong)

    def test_exact_decimal_comparisons(self):
        h = list(episode())
        h[-1] = h[-1][:-1]+(D("100.00000000000000000000000000001"),)
        with localcontext() as ctx:
            ctx.prec = 2
            self.assertEqual(choose(tuple(h)),("ZEC",72))

    def test_feed_agreement_on_both_fields(self):
        a = choose(episode(rises=6))
        self.assertEqual(a,("ZEC",24))
        for other, allowed in ((choose(episode(rises=4)),True),
                               (choose(episode(rises=7)),False),
                               (choose(episode((1,),rises=6)),False),
                               (choose(FLAT),False)):
            self.assertEqual(bool(a[0]) and a==other, allowed)
        self.assertFalse(bool(choose(FLAT)[0]))


if __name__=="__main__":
    unittest.main(verbosity=2)
