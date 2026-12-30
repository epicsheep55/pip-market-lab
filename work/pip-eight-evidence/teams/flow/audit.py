"""Reconcile the saved reports without importing the backtest."""
from decimal import Decimal
from hashlib import sha256
from math import floor, isclose
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent


def read(name, digest=None):
    raw = (HERE / name).read_bytes()
    if digest:
        assert sha256(raw).hexdigest() == digest
    return json.loads(raw)


def check():
    report = read('summary.json')
    record = read('ledger.json', report['ledger_sha256'])
    assert report['freeze_sha256'] == record['freeze_sha256']
    seal = read('freeze.json', report['freeze_sha256'])
    for f, expected in seal['files'].items():
        assert sha256((HERE.parents[1] / f).read_bytes()).hexdigest() == expected
    assert set(report['periods']) == set(record['periods']) == set(seal['order'])
    for p, data in record['periods'].items():
        cv = data['coverage']
        assert cv == report['coverage'][p]
        assert not data['gaps'] and cv['flow_bars_required'] == cv['flow_bars']
        assert len(data['checks']) == cv['valid_inputs'] == cv['decisions']
        eligible = set()
        for obs in data['checks']:
            assert obs['t'] % 21600 == 0
            enter = (obs['last_quote'] >= 500 and
                     Decimal(obs['buy6'])/Decimal(obs['quote6']) >= Decimal('.55') and
                     Decimal(obs['buy18'])/Decimal(obs['quote18']) <= Decimal('.50'))
            assert enter == (obs['status'] == 'signal')
            if enter:
                eligible.add(obs['t'])
        assert len(eligible) == cv['signals']
        for key, case in data['cases'].items():
            assert case['n'] + sum(case['skipped'].values()) == cv['signals']
            prev = -1
            amounts = []
            for x in case['trades']:
                assert x['signal'] in eligible and x['signal'] > prev
                assert x['signal'] + 300 == x['buy'] < x['sell'] <= x['buy'] + 259200
                assert 420000 <= x['cash_in'] <= 820000 and x['cash_in'] % 10000 == 0
                assert x['gas_left'] >= 1000000
                rate = .9915 if key in ('limits','both') else .999
                extra = .99 if key in ('stress','both') else 1
                assert x['raw'] == floor(x['cash_in']/1e6/x['entry']*rate*1e9)
                assert x['cash_out'] == floor(x['raw']/1e9*x['exit']*rate*extra*1e6)
                fees = (x['entry']+x['exit'])*.00005
                amount = (x['cash_out']-x['cash_in'])/1e6-fees-x['deposit']
                assert isclose(amount, x['net'], abs_tol=1e-12)
                amounts.append(amount)
                prev = x['sell']
            assert case['n'] == len(amounts) and case['win'] == sum(x>0 for x in amounts)
            assert isclose(sum(amounts), case['net'], abs_tol=1e-12)
            assert isclose(sum(amounts)-max(amounts, default=0), case['no_best'], abs_tol=1e-12)
            assert isclose(case['ending_dollars']-case['passive_dollars'],case['vs_idle'],abs_tol=1e-12)
        a = data['cases']['primary']
        assert report['periods'][p] == dict(n=a['n'], wins=a['win'], net=a['net'],
            stress=data['cases']['stress']['net'], no_best=a['no_best'])
        print(p, cv['valid_inputs'], 'decision checks and six case ledgers reconciled')


if __name__ == '__main__':
    check()
