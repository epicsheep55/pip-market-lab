"""Independently reconcile the written summaries and primary/stressed settlements."""
import json
from math import floor, isclose
from pathlib import Path

root = Path(__file__).resolve().parent
ledger = json.loads((root / 'ledger.json').read_bytes())
summary = json.loads((root / 'summary.json').read_bytes())
assert summary['strategies_tested'] == 1
assert set(ledger) == set(summary['periods']) == {'dev', 'a', 'b', 'ab', 'dec'}
for period, rec in ledger.items():
    s = summary['periods'][period]
    assert all(rec['primary'][k] == v for k, v in s.items() if k != 'stress')
    assert rec['stress']['net'] == s['stress']
    for name in ('primary', 'stress'):
        case = rec[name]
        gas = 10_000_000
        last = rec['lo'] - 1
        amounts = []
        for t in case['trades']:
            assert last < t['signal'] and t['signal'] % 21600 == 0
            assert t['buy'] == t['signal'] + 300 and t['buy'] < t['sell'] <= rec['hi']
            assert .42 <= t['cash_in'] / 1e6 and t['all_in'] <= t['cap'] + 1e-12
            assert isclose(t['all_in'], t['cash_in'] / 1e6 + .000804475 * t['entry'])
            cash_before = t['cash_left'] + t['cash_in'] - t['cash_out']
            assert isclose(t['cap'], min(.82, .1 * (cash_before / 1e6 + gas / 1e9 * t['entry'])))
            assert gas - 804475 >= 1_150_000
            gas -= 100_000
            assert gas == t['gas_left']
            assert t['raw'] == floor(t['cash_in'] / 1e6 / t['entry'] * .999 * 1e9)
            factor = 1 if name == 'primary' else .99
            assert t['cash_out'] == floor(t['raw'] / 1e9 * t['exit'] * .999 * factor * 1e6)
            amounts.append((t['cash_out'] - t['cash_in']) / 1e6 - .00005 * (t['entry'] + t['exit']))
            assert isclose(t['net'], amounts[-1], abs_tol=1e-12)
            last = t['sell']
        assert isclose(case['net'], sum(amounts), abs_tol=1e-12)
        assert case['n'] == len(amounts) and case['wins'] == sum(a > 0 for a in amounts)
        assert isclose(case['no_best'], sum(amounts) - max(amounts, default=0), abs_tol=1e-12)
        assert isclose(case['vs_idle'], case['ending_dollars'] - case['passive_dollars'], abs_tol=1e-12)
print('Five periods reconciled for primary and stressed fees.')
