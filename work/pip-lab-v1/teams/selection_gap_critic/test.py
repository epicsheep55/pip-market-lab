"""Only synthetic fixtures. Run with python -B -I -S."""
from fractions import Fraction
from math import floor
from pathlib import Path
from runpy import run_path
import unittest

ns = run_path(str(Path(__file__).with_name('check.py')))
how, support, cohort, eligibility = (ns[k] for k in ('how','support','cohort','eligibility'))


def bar(o=100, l=99, h=101, n=1):
    return (o, h, l, o, 1, n, 0)


def gross(ratio, stake=620000):
    return floor(stake * ratio) - stake


def booked(ratio, stake=620000):
    return floor(stake * (.998**2) * ratio) - stake - 6200


def reference(alternatives, stake=620000):
    if not alternatives or None in alternatives:
        return None
    return Fraction(sum(gross(r, stake) for r in alternatives), len(alternatives))


class Challenge(unittest.TestCase):
    def test_boundary(self):
        self.assertEqual(how([bar(),bar(85,84,90)], 4), ('opening_stop', .85))
        self.assertEqual(how([bar(),bar(84,82,90)], 4), ('opening_stop', .84))
        self.assertEqual(how([bar(),bar(86,85,90)], 4), ('intrahour', .85))
        self.assertEqual(how([bar(),bar(84,82,90)], 1), ('timed', .84))
        self.assertEqual(how([bar(l=85)], 1), ('intrahour', .85))

    def test_stale_and_no_peer(self):
        self.assertEqual(support([bar(),bar(n=0)]), 'endpoint_missing')
        self.assertEqual(support([bar(),bar(n=0),bar()]), 'interior_missing')
        self.assertEqual(cohort([]), 'none')
        self.assertEqual(cohort(['complete','endpoint_missing']), 'endpoint_missing')
        self.assertEqual(cohort(['complete','interior_missing']), 'interior_missing')
        self.assertIsNone(reference([]))
        self.assertIsNone(reference([1.5,None]))
        self.assertGreater(reference([1.5]), 0)
        self.assertLess(reference([1.5,0.3]), 0)

    def test_stop_clock_and_realization(self):
        picked = gross(.85)
        # Either an 80 or 105 peer mark can occur at the moment of the stop.
        self.assertEqual((picked-gross(1.05), picked-gross(.80)), (-124000,31000))
        self.assertEqual(picked - gross(1), -93000)
        self.assertEqual(picked - gross(.85), 0)
        with self.assertRaises(ValueError):
            how([bar(),bar(l=85),bar()], 6)

    def test_score_and_tie(self):
        names = ('BNBUSDT','BTCUSDT','SOLUSDT','XRPUSDT','ZECUSDT')
        feat = [[0,0,1],[0,0,1],[0,0,1],[0,0,-1],None]
        def admit(a, v, major, breadth, mood):
            return 0 if major and breadth == .75 else None
        self.assertEqual(eligibility(feat, names, 0, 1, admit, 0), ({1,2,3},{1,2}))
        with self.assertRaises(ValueError):
            eligibility(feat, names, 0, 1, admit, 2)
        with self.assertRaises(ValueError):
            eligibility(feat[:3], names[:3], 0, 1, admit, 0)

    def test_bridge(self):
        tickets = [(620000,1.04,[1.045,1.01,1.03]),(430000,.85,[1.5,None]),(420000,.95,[])]
        benchmark = difference = unsupported = charges = total = 0
        for stake, actual, peers in tickets:
            a, n, b = gross(actual, stake), booked(actual, stake), reference(peers, stake)
            total += n
            charges += a-n
            if b is None:
                unsupported += a
            else:
                benchmark += b
                difference += a-b
        self.assertEqual(benchmark+difference+unsupported-charges,total)
        self.assertEqual(booked(1),-8678)
        self.assertEqual(booked(1)-booked(1),0)
        self.assertEqual(booked(1)-gross(1),-8678)


if __name__ == '__main__':
    unittest.main(verbosity=2)

