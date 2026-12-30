"""Synthetic causality checks and independent accounting checks on the saved replay."""
import json
import math
import unittest
from regime import HERE, N, ORDER, signal, entries


def synthetic(mode, move, latest_six, turnover=500):
    def bar(price, volume=500):
        return (price, price, price, price, volume)
    q = {}
    for d in range(1, 32):
        exponent = (d-1) % 2 if mode == 'flat_trend' else -(d-1) * mode
        q[-d*N.D-N.S] = bar(100*math.exp(.01*exponent))
    q[-N.CH-N.S] = bar(100*math.exp(move-latest_six))
    q[-N.S] = bar(100*math.exp(move), turnover)
    return q


class Signals(unittest.TestCase):
    def test_momentum_only_past_known(self):
        q = synthetic(1, .02, .01)
        before = signal(q, 0)
        self.assertEqual(before['leg'], 'momentum')
        self.assertAlmostEqual(before['rms'], .01)
        self.assertAlmostEqual(before['z'], math.sqrt(30))
        q[0] = q[N.S] = (10000, 20000, 1, 7000, 0)
        self.assertEqual(before, signal(q, 0))
        self.assertIsNone(signal(synthetic(1, .005, .01), 0))

    def test_reversal(self):
        r = signal(synthetic('flat_trend', -.02, .01), 0)
        self.assertEqual(r['leg'], 'reversal')
        self.assertAlmostEqual(r['z'], 0)
        self.assertIsNone(signal(synthetic('flat_trend', -.02, 0), 0))
        self.assertIsNone(signal(synthetic('flat_trend', -.002, .01), 0))

    def test_cash(self):
        for q in (synthetic(-1, -.03, .01), synthetic(-1, .03, .01),
                  synthetic(0, .02, .01), synthetic(1, .02, .01, 499.99)):
            self.assertIsNone(signal(q, 0))
        with self.assertRaisesRegex(ValueError, 'missing bar'):
            entries({}, 40*N.D, 44*N.D)


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = json.loads((HERE / 'summary.json').read_bytes())
        cls.ledger = json.loads((HERE / 'ledger.json').read_bytes())

    def test_sample_and_schedule(self):
        self.assertEqual(self.summary['strategies_tested'], 1)
        self.assertEqual(tuple(self.ledger), ORDER)
        for period, doc in self.ledger.items():
            lo, hi = N.bounds(period)
            self.assertEqual((lo, hi), (doc['start'], doc['end_exclusive']))
            self.assertEqual(set(doc['cases']), set(N.CASES))
            ticks = [x['signal'] for x in doc['eligible']]
            self.assertEqual(ticks, sorted(set(ticks)))
            for t in ticks:
                self.assertEqual(t % N.CH, 0)
                self.assertTrue(lo <= t and t+N.S+N.T <= hi)
            for row in doc['cases'].values():
                self.assertEqual(row['n'] + sum(row['skipped'].values()), len(ticks))
                prev = lo - 1
                for trade in row['trades']:
                    t = trade['signal']
                    self.assertIn(t, ticks)
                    self.assertGreater(t, prev)
                    self.assertEqual(trade['buy'], t+N.S)
                    self.assertTrue(t+N.S < trade['sell'] <= t+N.S+N.T <= hi)
                    prev = trade['sell']

    def test_accounting_and_summary(self):
        for period, doc in self.ledger.items():
            base = doc['cases']['primary']
            brief = self.summary['periods'][period]
            amounts = [t['net'] for t in base['trades']]
            self.assertEqual(brief['n'], len(amounts))
            self.assertEqual(brief['wins'], sum(a>0 for a in amounts))
            self.assertAlmostEqual(brief['net'], sum(amounts))
            self.assertAlmostEqual(brief['stress'], doc['cases']['stress']['net'])
            self.assertAlmostEqual(brief['no_best'], sum(amounts) - max(amounts, default=0))
            for key, row in doc['cases'].items():
                f = N.CASES[key]
                gas = 10_000_000
                cash = None
                for i, t in enumerate(row['trades']):
                    if cash is None:
                        cash = t['cash_left'] + t['cash_in'] - t['cash_out']
                    equity = cash/N.U + gas/N.L*t['entry']
                    wrap = N.TEMP if not f.persist or i == 0 else 0
                    self.assertGreaterEqual(t['cash_in'], 420_000)
                    cost = t['cash_in']/N.U + (f.fee+wrap)/N.L*t['entry']
                    self.assertLessEqual(cost, min(.82, equity*.1)+1e-12)
                    self.assertLessEqual(t['cash_in'], cash)
                    cash += t['cash_out'] - t['cash_in']
                    self.assertEqual(cash, t['cash_left'])
                    self.assertGreaterEqual(gas-wrap-f.fee, 1_150_000)
                    self.assertGreaterEqual(t['cash_left'], 0)
                    gas -= f.fee*2 + (wrap if f.persist else 0)
                    self.assertEqual(t['gas_left'], gas)
                    expected = t['raw']/N.L*t['exit']*(1-f.bps/10000)*(1-f.extra/10000)
                    self.assertEqual(t['cash_out'], math.floor(expected*N.U))
                    fee = (t['entry']+t['exit'])*f.fee/N.L
                    rent = wrap*t['entry']/N.L if f.persist else 0
                    self.assertAlmostEqual(t['net'], (t['cash_out']-t['cash_in'])/N.U-fee-rent)
                self.assertAlmostEqual(row['net'], row['pre_network']-row['fees']-row['locked'])
                self.assertAlmostEqual(row['vs_idle'], row['ending_dollars']-row['passive_dollars'])


if __name__ == '__main__':
    unittest.main()
