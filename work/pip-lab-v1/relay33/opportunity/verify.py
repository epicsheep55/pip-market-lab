"""PIP-454. Read-only reconciliation of the calendar and settled-sale checks."""
import csv
import json
import runpy
import sys
from decimal import Decimal as D
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]


def cents(value):
    return format(D(value) * 100, '+.3f').replace('-', '−')


def verify():
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError('Use Python 3.12 with assertions enabled.')
    owners = json.loads((HERE / 'Owners.json').read_text(encoding='utf-8'))
    assert len(owners) == 3 and len({o['file'] for o in owners}) == 3
    assert {o['id'] for o in owners} == {'opportunity','months','critic'}
    for o in owners:
        path = (HERE / o['file']).resolve()
        assert path.is_relative_to(HERE) and path.stat().st_size > 100 and o['task']
    calendar = runpy.run_path(str(HERE / 'months/check.py'))
    saved = (HERE / 'months/Result.json').read_text(encoding='utf-8')
    assert saved == calendar['serialized']()
    record = json.loads(saved)
    assert record['paired_month_rows'] == 80
    assert record['missing_month_rows'] == record['missing_prices'] == record['unresolved_sales'] == 0
    critical = runpy.run_path(str(HERE / 'critic/check.py'))['check']()
    cases = {(r['window'],r['feed'],r['micro']):r for r in record['rows']}
    assert len(cases) == len(record['rows']) == 8 and cases.keys() == critical.keys()
    report = (HERE / 'Review.md').read_text(encoding='utf-8')
    with (LAB / 'relay128/ideas/Monthly.csv').open(encoding='utf-8-sig', newline='') as f:
        monthly = list(csv.DictReader(f))
    for r in monthly:
        k = r['window'], r['feed'], int(r['micro'])
        assert critical[k]['deltas'][r['month']] == F(r['delta'])
    for k,c in cases.items():
        a = critical[k]
        assert (a['wins'], a['ties'], a['losses']) == (c['wins'], c['ties'], c['losses'])
        assert F(c['median']) == a['median'] and F(c['total']) == a['total']
        assert c['ties'] == 0 and c['months'] == len(a['deltas']) == len(a['omit'])
        assert a['deltas'][c['peak_month']] == F(c['peak_difference']) == max(a['deltas'].values())
        assert a['omit'][c['peak_month']] == F(c['residual']) == min(a['omit'].values()) < 0
        reversing = [m for m,t in a['omit'].items() if a['total'] * t < 0]
        assert reversing == ['2025-10' if k[0]=='full' else '2026-08']
        assert (a['total'] < 0) == (k[:2] == ('restart','binance'))
    for feed in ('kucoin','binance'):
        for window in ('full','restart'):
            pair = [cases[window,feed,m] for m in (0,200)]
            a,b = pair
            assert a['wins'] == b['wins'] and a['peak_month'] == b['peak_month']
            values = [' / '.join(cents(x[field]) for x in pair) for field in ('median','residual')]
            name = 'KuCoin' if feed == 'kucoin' else 'Binance'
            line = f"| {window.title()} {name} | {a['wins']}/{a['months']} | {values[0]} | {a['peak_month']} | {values[1]} |"
            assert line in report, line
    for micro in ('0','200'):
        restart = [r for r in monthly if (r['window'], r['feed'], r['micro']) == ('restart','binance',micro)]
        assert {r['month'] for r in restart if F(r['delta']) > 0 and F(r['delayed_net']) < 0} == {'2026-09','2026-11'}
        assert {r['month'] for r in restart if F(r['delta']) > 0 and F(r['delayed_net']) > 0} == {'2026-10'}
    print('PIP-454 OK | 80 paired UTC exit months | 6 gains reversed by one omission | 0 new sales')


if __name__ == '__main__':
    verify()
