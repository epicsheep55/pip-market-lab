"""PIP-396. Read only the PIP-388 release and its settled sale records."""
import csv
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / 'ideas/round47'
SCOPE = '22b60a0009ff9b4020dddd135287ead7cf8dcf81badd2db45f1e59dd40a90b3e'
RELEASE = 'c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c'
AGREEMENT = '2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a'
CELLS = tuple((f, m) for f in ('kucoin','binance') for m in ('0','200'))
MONTHS = [f'{2025 + i//12}-{i%12+1:02}' for i in range(7,24)]
STARTS = MONTHS[:13]
TESTS = ('net','less_sale','less_coin','less_month')
CASH = D('8')


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def read(name):
    with (SOURCE / name).open(encoding='utf-8-sig', newline='') as source:
        return list(csv.DictReader(source))


def edge(i):
    return MONTHS[i] + '-01T00:00Z'


def amount(row):
    return D(row['credit']) - D(row['debit'])


def score(rows):
    """Independent positive-only deletions. Return dollar differences from cash."""
    sales, coins, months = {}, defaultdict(D), defaultdict(D)
    for r in rows:
        t, value = r['exit'], amount(r)
        assert t not in sales and D(r['net']) == value
        sales[t] = value
        coins[r['symbol']] += value
        months[t[:7]] += value
    total = sum(sales.values(), D())
    answer = dict(n=len(rows), net=total)
    for kind, values in (('sale',sales), ('coin',coins), ('month',months)):
        top = max([D(), *values.values()])
        answer[kind] = min(k for k, v in values.items() if v == top) if top else ''
        answer[kind + '_net'] = top
        answer['less_' + kind] = total - top
    answer['symbol'] = next((r['symbol'] for r in rows if r['exit'] == answer['sale']), '')
    answer['up_coins'] = sum(v > 0 for v in coins.values())
    answer['up_months'] = sum(v > 0 for v in months.values())
    return answer


def check_prior(rows, control):
    """Compare to published PIP-388 metrics without scoring any restart ledger."""
    s = score(rows)
    assert s['n'] == int(control['sales'])
    for label, field in zip(('cash','no_best','no_asset','no_month'),TESTS):
        assert s[field] + CASH == D(control[label]), (label, s[field], control[label])
    assert s['month'] == control['best_month']
    assert s['sale_net'] == D(control['new_best'])


def archive():
    assert digest(HERE/'Scope.md') == SCOPE
    assert digest(SOURCE/'Release.json') == RELEASE
    assert digest(SOURCE/'Agreement.json') == AGREEMENT
    release, agreement = [json.loads((SOURCE / f).read_bytes()) for f in ('Release.json','Agreement.json')]
    for receipt in release, agreement:
        assert receipt['accepted_for_live_use'] is False and receipt['passed'] is False
        assert receipt['verified'] == {'Accounts':8, 'Reviews':9744, 'Sales':678}
    assert release['agreement'] == AGREEMENT and release['restart_reused_sales'] == 96
    for name in ('Accounts.csv','Reviews.csv','Sales.csv','Monthly.csv','Summary.csv'):
        actual = digest(SOURCE / name)
        assert release['files'][name] == actual
        if name in agreement['files']:
            assert actual == agreement['files'][name]
    key = lambda r: (r['window'], r['feed'], r['micro'])
    accounts = {key(r):r for r in read('Accounts.csv')}
    controls = {key(r):r for r in read('Summary.csv')}
    assert set(controls) == set(accounts) == {(w,*cell) for cell in CELLS for w in ('full','restart')}
    sales = read('Sales.csv')
    assert len(sales) == 678 and {key(r) for r in sales} == set(accounts)
    for group, row in accounts.items():
        assert not row['problem'] and all(D(row[k]) == 0 for k in ('missing','unresolved','outstanding_debit'))
        assert all(controls[group][k] == row[k] for k in ('sales','cash','no_best','no_asset'))
    cases = {}
    for cell in CELLS:
        rows = cases[cell] = [r for r in sales if key(r) == ('full',*cell)]
        balance, free = CASH, edge(0)
        for r in rows:
            assert free <= r['entry'] <= r['exit'] < edge(16)
            t = datetime.fromisoformat
            assert t(r['decision']) + timedelta(hours=1) == t(r['entry'])
            assert r['reason'] in ('stop','time')
            assert (t(r['exit']) - t(r['entry']) == timedelta(days=1)) == (r['reason'] == 'time')
            assert 0 < D(r['debit']) <= D(r['cap'])
            balance += amount(r)
            assert balance == D(r['settled'])
            free = r['exit']
        check_prior(rows, controls[('full',*cell)])
        # Matching uses full rows only and the previously published restart totals.
        check_prior([r for r in rows if r['exit'] >= edge(12)], controls[('restart',*cell)])
    assert sum(map(len,cases.values())) == 582
    return cases


def slices(rows):
    for i, start in enumerate(STARTS):
        group = [r for r in rows if edge(i) <= r['exit'] < edge(i+4)]
        stripped = [r for r in group if edge(i) <= r['entry']]
        yield start, score(group), score(stripped)

