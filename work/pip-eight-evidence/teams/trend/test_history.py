"""Synthetic intact, flat-gap and open-gap tests for the historical adapter."""
import unittest

import history as h


class TapeTests(unittest.TestCase):
    def setUp(self):
        self.lo, self.hi = h.n.stamp('2021-01-01'), h.n.stamp('2021-02-01')
        data = bytearray((self.hi - h.BASE) // h.S * h.RECORD.size)
        self.q = h.Tape(data)
        for stamp in range(h.BASE, self.hi, h.S):
            self.put(stamp, 100.)

    def put(self, stamp, price):
        h.RECORD.pack_into(self.q.data, (stamp - h.BASE) // h.S * h.RECORD.size,
                           price, price, price, price, 1000.)
        if price == 0:
            self.q.gaps.append(stamp)

    def test_clean_replay_agrees(self):
        self.put(self.lo - h.S, 101.)
        self.put(self.lo + h.CH - h.S, 99.)
        result = h.period(self.q, self.lo, self.hi)
        self.assertEqual(result['n'], 1)
        self.assertEqual(result['primary']['trades'][0]['reason'], 'channel')
        self.assertNotIn('gap_sensitivity', result)

    def test_gap_following_entry_invalidates_all(self):
        self.put(self.lo - h.S, 101.)
        self.put(self.lo + 2 * h.S, 0.)
        result = h.period(self.q, self.lo, self.hi)
        self.assertIsNone(result['net'])
        self.assertIsNone(result['gap_sensitivity']['net'])
        self.assertIn('unresolved', result['gap_sensitivity']['status'])

    def test_gap_while_flat_requires_rebuilt_history(self):
        self.put(self.lo + h.S, 0.)
        self.put(self.lo + 20 * h.n.D - h.S, 101.)
        self.put(self.lo + 20 * h.n.D + h.CH - h.S, 102.)
        result = h.period(self.q, self.lo, self.hi)
        self.assertIsNone(result['net'])
        self.assertEqual(result['omitted_decisions'], 80)
        case = result['gap_sensitivity']
        self.assertEqual(case['n'], 1)
        self.assertEqual(case['primary']['trades'][0]['signal'], self.lo + 20 * h.n.D + h.CH)


if __name__ == '__main__':
    unittest.main()
