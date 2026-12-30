"""Offline synthetic checks for the unmodified public spot classifier.

Only agents/spot_panel.py is executed. The 43-row cap and packet selection
below model specific wrapper behaviors. This is not a full wrapper replay.
"""
from pathlib import Path
import sys
from types import SimpleNamespace as Row
import unittest

SOURCE = Path(__file__).resolve().parents[2] / 'pip-marks' / 'agents'
sys.path.insert(0, str(SOURCE))
import spot_panel as public
sys.path.pop(0)

T = 2000


def row(base='SOL', quote='USDC', **changes):
    fields = dict(base=base, quote=quote, symbol=base + quote, at=T,
                  bid=99.99, ask=100.01, price=100, low=97, high=102,
                  vwap=99, volume=30000000, trades=60000, pct24=1,
                  bid_usd=5000, ask_usd=5000, minimum=1)
    return Row(**{**fields, **changes})


def history(ages, prices=None):
    return tuple((T-a, (prices or {}).get(a, 99.5)) for a in ages)


HIST = history((900, 750, 600, 450, 300, 150))
REF = row('BTC')


def evaluate(s=None, ref=REF, past=HIST):
    return public.evaluate(s or row(), 'majors', ref, past, T)


def vote(panel, name):
    return next(v['vote'] for v in panel['votes'] if v['agent'] == name)


def reference(usable, quote):
    # Deliberately scope this to prevalidated, nonquarantined synthetic inputs.
    rows = [q for q in usable if q.symbol == 'BTC' + quote]
    return rows[0] if len(rows) == 1 else None


class Synthetic(unittest.TestCase):
    def test_baseline(self):
        p = evaluate()
        self.assertEqual((p['passed'], p['yes'], p['waiting']), (True, 12, 0))

    def test_43_row_window(self):
        for cadence, anchors in ((20, {300:300}), (21, {300:315, 900:903})):
            full = history(range(cadence * 50, 0, -cadence))
            self.assertTrue(evaluate(past=full)['passed'])
            capped = full[-43:]
            moves, _ = public._changes(capped, row())
            self.assertEqual({k:v[0] for k,v in moves.items()}, anchors)
            panel = evaluate(past=capped)
            self.assertEqual(panel['passed'], cadence == 21)
            self.assertEqual(panel['yes'], 11 if cadence == 20 else 12)
            self.assertEqual(panel['waiting'], int(cadence == 20))

    def test_anchor_eligibility(self):
        ages = [990, 899, 750, 600, 450, 390, 301, 299, 150]
        prices = {990:99, 899:98, 390:90, 301:100, 299:101}
        moves, _ = public._changes(history(ages, prices), row(price=101))
        self.assertEqual(moves[300], (301, 1))
        self.assertEqual(moves[900], (990, 200/99))

    def test_gap(self):
        self.assertTrue(evaluate()['passed'])
        broken = history((900, 750, 600, 449, 300, 150))
        p = evaluate(past=broken)
        self.assertEqual(vote(p, 'CHANGE_5M'), 'YES')
        self.assertEqual(vote(p, 'CHANGE_15M'), 'WAIT')
        self.assertEqual((p['yes'], p['passed']), (11, False))
        terminal = history((900, 750, 600, 450, 300, 151))
        self.assertEqual(evaluate(past=terminal)['waiting'], 2)

    def test_snapshot_boundary(self):
        for at in (1879.999, 2000.001):
            self.assertEqual(evaluate(row(at=at))['waiting'], 12)
        self.assertEqual(public._problem(row(at=1880), T), '')
        self.assertTrue(evaluate(ref=row('BTC', at=1880))['passed'])
        self.assertEqual(vote(evaluate(ref=row('BTC', at=1879.999)), 'MARKET_RISK'), 'WAIT')

    def test_duplicate_and_quote_identity(self):
        good, bad, alternate = row('BTC', pct24=-3), row('BTC', pct24=-5), row('BTC','USDT')
        self.assertEqual(vote(evaluate(ref=good), 'MARKET_RISK'), 'YES')
        self.assertEqual(vote(evaluate(ref=bad), 'MARKET_RISK'), 'NO')
        for packet in ([good, bad, alternate], [bad, good], [good, good], [alternate], []):
            ref = reference(packet, 'USDC')
            self.assertIsNone(ref)
            self.assertEqual(vote(evaluate(ref=ref), 'MARKET_RISK'), 'WAIT')
        self.assertEqual(vote(evaluate(ref=alternate), 'MARKET_RISK'), 'WAIT')

    def test_quote_switch(self):
        def select(rows):
            return max(rows, key=lambda r: (r.volume, r.quote == 'USDC'))
        usd, alt = row(), row(quote='USDT')
        self.assertEqual(select([alt, usd]), usd)
        newer = select([usd, row(quote='USDT', volume=usd.volume+1)])
        self.assertEqual(newer.quote, 'USDT')
        by_symbol = {usd.symbol:HIST}
        fresh = evaluate(newer, row('BTC', 'USDT'), by_symbol.get(newer.symbol, ()))
        self.assertEqual(fresh['waiting'], 2)
        self.assertTrue(evaluate(newer, row('BTC', 'USDT'), HIST)['passed'])

    def test_invalid_book(self):
        for bid, ask in ((100,100), (101,100), (0,101), (99,float('nan'))):
            self.assertEqual(evaluate(row(bid=bid, ask=ask))['waiting'], 12)

    def test_frozen_range_and_state(self):
        self.assertFalse(public._problem(row(high=100.1, price=100.05), T))
        self.assertEqual(evaluate(row(high=100.1, price=100.2))['waiting'], 12)
        self.assertEqual(evaluate(row(price=100.05), past=HIST+((T,100),))['waiting'], 2)
        self.assertTrue(evaluate(row(price=100.05), past=HIST)['passed'])

    def test_midpoint(self):
        for x, expect in ((100.12,'YES'), (100.16,'NO')):
            p = evaluate(row(price=x))
            self.assertEqual(p['spread_bps'], 2)
            self.assertEqual(vote(p, 'LIQUIDITY_DATA'), expect)
        self.assertEqual(vote(evaluate(), 'BEST_BID'), 'YES')
        self.assertEqual(vote(evaluate(row(bid_usd=4990)), 'BEST_BID'), 'NO')

    def test_late_receipt(self):
        rows = [(1998,2001), (1994,1996)]
        self.assertEqual(max(at for at, received in rows if 0 <= T - at <= 120), 1998)
        self.assertEqual(max(at for at, received in rows if at <= received <= T), 1994)

    def test_coverage_bounds(self):
        paired = 36 - (9 + 5 - 3)
        self.assertEqual((paired, 6, 6 + 36 - paired), (25, 6, 17))


if __name__ == '__main__':
    edge = evaluate(row(price=100.15))
    reason = next(v['reason'] for v in edge['votes'] if v['agent']=='LIQUIDITY_DATA')
    print('Synthetic midpoint 100, last 100.15:', vote(edge, 'LIQUIDITY_DATA'), reason)
    unittest.main()
