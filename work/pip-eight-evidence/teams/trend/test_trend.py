"""Synthetic checks only. No archive access in this file."""
import unittest
import trend as tr

S, CH = tr.S, tr.CH
PRIMARY = tr.n.CASES['primary']
STRESS = tr.n.CASES['stress']


def bar(p, volume=1000):
    return p, p, p, p, volume


def tape():
    return {t: bar(100) for t in range(-80 * CH - S, 4 * CH, S)}


class ChannelTests(unittest.TestCase):
    def test_signal_timing_and_threshold(self):
        q = tape()
        self.assertEqual(tr.signals(q, 0, 4 * CH), ([], set()))
        q[-S] = bar(101, 499)
        self.assertEqual(tr.signals(q, 0, 4 * CH)[0], [])
        q[-S] = bar(101, 500)
        q[0] = bar(160)
        q[S] = bar(102)
        q[CH - S] = bar(99)
        q[CH] = bar(98)
        q[CH + S] = bar(97)
        cal = tr.signals(q, 0, 4 * CH)
        self.assertEqual(cal, ([0], {CH + S}))
        result = tr.replay(q, 0, 4 * CH, cal, PRIMARY)
        trade = result['trades'][0]
        self.assertEqual((trade['entry'], trade['exit'], trade['reason']), (102, 97, 'channel'))
        self.assertEqual(trade['sell'], CH + S)

    def test_preceding_samples_and_missing_bar(self):
        q = tape()
        q[-S] = bar(101)
        q[-80 * CH - S] = bar(102)
        self.assertEqual(tr.signals(q, 0, CH)[0], [])
        del q[CH - 2 * S]
        with self.assertRaises(tr.Incomplete):
            tr.signals(q, 0, CH)

    def test_delay_stop_beats_pending_exit(self):
        q = tape()
        q[CH] = (100, 100, 70, 98, 1000)
        result = tr.replay(q, 0, 4 * CH, ([0, CH], {CH + S}), PRIMARY)
        self.assertEqual(result['n'], 1)
        trade = result['trades'][0]
        self.assertEqual((trade['reason'], trade['sell'], trade['exit']), ('stop', CH + S, 70))
        self.assertEqual(result['skipped'], {'overlap': 1})

    def test_entry_bar_stop_and_scheduled_close(self):
        q = tape()
        q[S] = (100, 101, 88, 100, 1000)
        res = tr.replay(q, 0, 4 * CH, ([0, CH], set()), PRIMARY)
        self.assertEqual([x['reason'] for x in res['trades']], ['stop', 'scheduled close'])
        self.assertEqual(res['trades'][0]['sell'], 2 * S)
        self.assertAlmostEqual(res['no_best'], res['trades'][0]['net'])
        self.assertEqual(res['gas'], 9_800_000)

    def test_cost_bound_and_parent_accounting(self):
        q = tape()
        for fr in (PRIMARY, STRESS):
            r = tr.replay(q, 0, 4 * CH, ([0], set()), fr)
            t = r['trades'][0]
            self.assertEqual(t['cash_in'], 710_000)
            self.assertAlmostEqual(t['cap'], .8)
            self.assertAlmostEqual(t['all_in'], .7904475)
            self.assertAlmostEqual(t['fee'], .01)
            benchmark = tr.n.path(q, [0], 0, 4 * CH, fr, benchmark=True)
            for field in ('net', 'gas', 'ending_dollars', 'no_best', 'fees', 'vs_idle'):
                self.assertAlmostEqual(r[field], benchmark[field])
        self.assertLess(tr.replay(q, 0, 4 * CH, ([0], set()), STRESS)['net'],
                        tr.replay(q, 0, 4 * CH, ([0], set()), PRIMARY)['net'])

    def test_stop_can_trigger_on_net_before_price(self):
        q = tape()
        q[S] = (300, 300, 268, 275, 1000)
        r = tr.replay(q, 0, 4 * CH, ([0], set()), PRIMARY)
        self.assertEqual(r['trades'][0]['reason'], 'stop')
        self.assertEqual(r['trades'][0]['exit'], 268)

    def test_below_minimum_is_blocked(self):
        q = tape()
        q[S] = bar(550)
        r = tr.replay(q, 0, 4 * CH, ([0], set()), PRIMARY)
        self.assertEqual(r['skipped'], {'ticket': 1})
        self.assertEqual(r['net'], 0)


if __name__ == '__main__':
    unittest.main()
