"""Synthetic edge cases and independent checks on the recorded replay."""
import hashlib
import json
from math import floor
import unittest

import horizon as h

T = h.stamp('2025-01-06')
S, WEEK = h.S, h.WEEK
BASE = h.CASES['primary']


def bar(px=100., low=None, vol=5000.):
    return (px, px, low if low is not None else px, px, vol)


def marks(t=T):
    # The previous 12 marks span 80 to 120. Cross up through 100.
    history = [101., 99., 80., 120.] + [100.] * 9
    return {t - i * WEEK - S: bar(px) for i, px in enumerate(history)}


def market():
    q = marks()
    q.update(dict.fromkeys(range(T, T + h.HOLD + 3 * S, S), bar(101.)))
    return q


class Rules(unittest.TestCase):
    def test_known_marks_and_strict_cross(self):
        q = marks()
        self.assertEqual(h.levels(q, T), (True, False))
        q[T] = bar(12345.)
        q[T + S] = bar(1.)
        self.assertTrue(h.levels(q, T)[0])
        q[T - S] = bar(100.)
        self.assertFalse(h.levels(q, T)[0])
        q[T - S] = bar(101., vol=499.99)
        self.assertFalse(h.levels(q, T)[0])
        q[T - S] = bar(101., vol=500.)
        q[T - WEEK - S] = bar(100.)
        self.assertTrue(h.levels(q, T)[0])
        q[T - WEEK - S] = bar(101.)
        self.assertFalse(h.levels(q, T)[0])

    def test_embargo_and_missing(self):
        q = marks()
        ticks, skipped = h.signals(q, T, T + h.HOLD)
        self.assertFalse(ticks)
        self.assertEqual(skipped['embargo'], 8)
        self.assertEqual(h.signals(q, T, T + h.HOLD + S)[0], [T])
        del q[T - 12 * WEEK - S]
        self.assertEqual(h.signals(q, T, T + h.HOLD + S)[1]['missing_marks'], 1)

    def test_caps(self):
        self.assertEqual(BASE.allowed(7387100, 10000000, 61.29), (750000, None))
        self.assertEqual(BASE.allowed(419999, 10000000, 61.29)[1], 'ticket')
        self.assertEqual(BASE.allowed(7400000, 1954474, 61.29)[1], 'gas')
        self.assertEqual(h.CASES['full'].allowed(7000000, 10000000, 100.)[1], 'full reserve')
        self.assertEqual(h.CASES['fixed_full'].allowed(7387100, 10000000, 250.)[0], 750000)
        self.assertEqual(BASE.allowed(9000000, 10000000, 61.29)[0], 770000)

    def test_fill_delay_stop_and_overlap(self):
        q = market()
        q[T] = bar(110., low=1.)
        q[T + S] = bar(101., low=70.)
        t2 = T + 2 * S
        a = h.replay(q, T, T + h.HOLD + 4 * S, [T, t2], BASE)
        self.assertEqual(a['n'], 1)
        self.assertEqual(a['skipped'], {'overlap': 1})
        tr = a['trades'][0]
        self.assertEqual((tr['buy'], tr['sell'], tr['reason'], tr['exit']), (T + S, t2, 'stop', 70.))
        self.assertLess(tr['net'], -.15 * tr['buy_micro'] / h.U)
        self.assertEqual(tr['gas_lamports'], h.INITIAL_GAS - 2 * h.FEE)
        self.assertAlmostEqual(tr['fee'], .00005 * 171.)

    def test_channel_exit_at_delayed_open(self):
        q = market()
        q[T + WEEK - S] = bar(89.)
        q[T + WEEK] = bar(90.)
        q[T + WEEK + S] = bar(93.)
        t = h.replay(q, T, T + h.HOLD + S, [T], BASE)['trades'][0]
        self.assertEqual((t['reason'], t['days'], t['exit']), ('channel', 7., 93.))
        q[T + WEEK] = bar(90., low=40.)
        t = h.replay(q, T, T + h.HOLD + S, [T], BASE)['trades'][0]
        self.assertEqual((t['reason'], t['exit']), ('stop', 40.))

    def test_duration_and_sale_stress(self):
        q = market()
        t = h.replay(q, T, T + h.HOLD + S, [T], BASE)['trades'][0]
        alt = h.replay(q, T, T + h.HOLD + S, [T], h.CASES['stress'])['trades'][0]
        self.assertEqual(t['days'], 56)
        self.assertEqual(t['reason'], 'time')
        self.assertLess(alt['net'], t['net'])
        self.assertAlmostEqual(alt['net'], t['net'] - .01 * t['returned_micro'] / h.U, places=5)
        self.assertEqual(t['returned_micro'], floor(t['qty_lamports'] * 101 * 999 / 1_000_000))

    def test_unresolved_blocks_continuation(self):
        q = market()
        del q[T + 4 * S]
        a = h.replay(q, T, T + 2 * h.HOLD + S, [T, T + WEEK], BASE)
        self.assertEqual(a['n'], 0)
        self.assertEqual(a['pending']['first_missing'], h.iso(T + 4 * S))
        for x in ('net', 'vs_idle', 'fees', 'no_best', 'ending', 'interval'):
            self.assertIsNone(a[x])

    def test_flat_benchmark(self):
        q = market()
        t = h.replay(q, T, T + h.HOLD + S, [], BASE, True)
        self.assertEqual(t['n'], 1)
        self.assertLess(t['net'], 0)
        self.assertAlmostEqual(t['net'], t['vs_idle'])
        self.assertAlmostEqual(t['idle'], 8.)
        self.assertAlmostEqual(t['gross'], 0.)


class RecordedStudy(unittest.TestCase):
    def test_reconciliation(self):
        data = json.loads((h.HERE / 'Results.json').read_bytes())
        self.assertEqual(data['plan_sha256'], hashlib.sha256((h.HERE / 'Plan.md').read_bytes()).hexdigest())
        self.assertEqual(data['code_sha256'], hashlib.sha256((h.HERE / 'horizon.py').read_bytes()).hexdigest())
        for label, rec in data['data'].items():
            lo, hi = map(h.stamp, h.SPLITS[label])
            for k in h.CASES:
                for kind in ('active', 'passive'):
                    result = rec[k][kind]
                    last = lo - 1
                    for i, tr in enumerate(result['trades'], 1):
                        self.assertGreater(tr['signal'], last)
                        self.assertEqual(tr['buy'], tr['signal'] + S)
                        self.assertGreater(tr['sell'], tr['buy'])
                        self.assertLessEqual(tr['sell'], hi)
                        self.assertLessEqual(tr['debit'], tr['cap'] + 1e-10)
                        self.assertLessEqual(tr['cap'], .82)
                        self.assertGreaterEqual(tr['buy_micro'], 420000)
                        self.assertEqual(tr['gas_lamports'], h.INITIAL_GAS - 2 * i * h.FEE)
                        self.assertAlmostEqual(tr['net'], (tr['returned_micro'] - tr['buy_micro']) / 1e6 - tr['fee'])
                        last = tr['sell']
                    if result['pending']:
                        self.assertIsNone(result['net'])
                    else:
                        self.assertAlmostEqual(result['net'], sum(t['net'] for t in result['trades']))
                        self.assertAlmostEqual(result['ending'] - result['idle'], result['vs_idle'])
                        self.assertGreaterEqual(result['friction'] + 1e-10, result['fees'])
                        if k.startswith('fixed'):
                            self.assertAlmostEqual(result['vs_idle'], result['net'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
