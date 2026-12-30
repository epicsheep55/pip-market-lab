"""Deterministic synthetic checks. Run from work/pip-eight-evidence."""
from collections import Counter
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shadow as s

n = s.n
LO = n.stamp('2026-01-01')
END = LO + 10*n.D


def tape():
    return {t: (80., 81., 79., 80., 500.) for t in range(LO-n.S, END, n.S)}


class TestShadow(unittest.TestCase):
    def test_bucket_and_embargo(self):
        q = tape()
        q[LO-n.S] = (80., 81., 79., 80., 499.)
        pops = s.buckets(q, LO, END, False, set(), [LO+n.D])
        self.assertEqual(pops['2026-01 00'][1], list(range(LO+n.D, END-3*n.D, n.D)))
        self.assertEqual(s.stamp_bucket(n.stamp('2026-02-01T18:00')), '2026-02 18')

    def test_channel_excludes_same_clock_exit_and_retains_last_hour(self):
        q = tape()
        pops = s.buckets(q, LO, END, True, {LO+3*n.CH+n.S}, [END-n.CH])
        values = pops['2026-01 18'][1]
        self.assertNotIn(LO+3*n.CH, values)
        self.assertIn(END-n.CH, values)
        self.assertEqual(len(values), 9)

    def test_sampling_is_sorted_distinct_and_stratified(self):
        moments = [LO, LO+n.D, LO+3*n.D+n.CH, LO+n.CH]
        pops = s.buckets(tape(), LO, END, False, set(), moments)
        a, b = random.Random(19), random.Random(19)
        for _ in range(50):
            result = s.sample(pops, a)
            self.assertEqual(result, s.sample(pops, b))
            self.assertEqual(result, sorted(set(result)))
            self.assertEqual(Counter(map(s.stamp_bucket, moments)), Counter(map(s.stamp_bucket, result)))

    def test_missing_and_repeated_observation_fail(self):
        with self.assertRaises(ValueError):
            s.buckets(tape(), LO, END, False, set(), [LO, LO])
        with self.assertRaises(ValueError):
            s.buckets(tape(), LO, END, False, set(), [END-n.CH])

    def test_nonoverlap_and_stress(self):
        ticks = [LO, LO+3*n.D, LO+3*n.D+n.CH]
        base = s.replay(tape(), LO, END, ticks, set(), False)
        heavy = s.replay(tape(), LO, END, ticks, set(), False, stress=True)
        self.assertEqual(base['n'], 2)
        self.assertEqual(base['skipped'], {'overlap': 1})
        self.assertEqual(heavy['n'], 2)
        self.assertLess(heavy['net'], base['net'])
        self.assertLess(base['net'], 0)

    def test_channel_overlap_and_final_close(self):
        ticks = [LO, LO+n.CH, END-n.CH]
        base = s.replay(tape(), LO, END, ticks, {LO+n.CH+n.S}, True)
        self.assertEqual(base['n'], 2)
        self.assertEqual(base['skipped'], {'overlap': 1})
        self.assertEqual(base['trades'][-1]['sell'], END)
        self.assertEqual(base['trades'][0]['reason'], 'channel')

    def test_tie_counts_and_bounds(self):
        report = s.metric([0, .01, -.02, .01], .01)
        self.assertEqual(report['count_ge_observed'], 2)
        self.assertEqual(report['positive'], 2)
        self.assertEqual(report['median'], .005)
        self.assertEqual(report['p95'], .01)
        self.assertEqual(report['p05'], -.02)


if __name__ == '__main__':
    unittest.main()
