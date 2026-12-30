"""Verify archived daily controls, without importing or executing a trading rule."""
import csv
import hashlib
import io
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D, getcontext
from itertools import product
from pathlib import Path

assert __debug__
getcontext().prec = 50
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
P = ROOT / 'source'
C = ROOT / 'evidence/round21/calculator'
AGREEMENT = 'a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3'
ONE = timedelta(hours=1)
END = datetime.fromisoformat('2026-12-01T00:00Z')
START = {w: datetime.fromisoformat(f'{y}-08-01T00:00Z') for w, y in [('full', 2025), ('restart', 2026)]}
FEEDS = ('kucoin', 'binance')
KEYS = tuple(product(START, FEEDS, ('0', '200')))


def check(path, digest):
    with path.open('rb') as f:
        assert hashlib.file_digest(f, 'sha256').hexdigest() == digest, path


def load(path):
    return json.loads(path.read_bytes())


def verify_files(root, files):
    for name, digest in files.items():
        check(root / name, digest)


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        yield from csv.DictReader(f)


def pin():
    check(P / 'Agreement.json', AGREEMENT)
    link = load(P / 'Agreement.json')
    for path, field in [(P / 'check.py', 'program'), (P / 'Receipt.json', 'primary'),
                        (C / 'Receipt.json', 'secondary'), (P / 'Stop.json', 'stop'),
                        (C.parent / 'Attribution.csv', 'attribution')]:
        check(path, link[field])
    first, second = load(P / 'Receipt.json'), load(C / 'Receipt.json')
    assert first['passed'] == second['consistent_advantage'] == link['passed'] == False
    assert not (second['failures'] or second['missing'] or second['unresolved'])
    check(P / 'Cost-inputs.json', first['inputs'])
    verify_files(ROOT, load(P / 'Cost-inputs.json'))
    verify_files(P, first['files'])
    verify_files(ROOT, second['inputs'])
    verify_files(C, second['outputs'])
    verify_files(C, load(C / 'Frozen.json')['outputs'])
    choices = load(P / 'Choices.json')
    check(P / 'Inputs.json', choices['inputs'])
    verify_files(P, choices['files'])
    original, independent = list(rows(P / 'Picks.csv')), list(rows(C / 'Choices.csv'))
    picks = {r['decision']: (r['kucoin'], r['binance']) for r in original}
    audit = {r['decision_utc']: (r['kucoin'], r['binance']) for r in independent}
    assert picks == audit and len(picks) == len(original) == len(independent) == link['elections'] == 1948
    return first, second, link, picks


def matched(root, kind):
    found = defaultdict(dict)
    count = 0
    for r in rows(root / (kind + '.csv')):
        count += 1
        if r['mode'] != 'daily' or r['signal'] != r['execution']:
            continue
        k = r['window'], r['signal'], r['micro']
        t = r.get('decision', '')
        assert k in KEYS and t not in found[k]
        found[k][t] = r
    assert set(found) == set(KEYS)
    return found, count


def equal(a, b, fields):
    for name in fields.split():
        assert D(a[name]) == D(b[name]), (name, a[name], b[name])


def charges(row, m):
    units = D(row['units'])
    fee = D(m) / 1000000
    principal = units * D(row['buy'])
    debit = principal * D('1.001') + fee
    credit = units * D(row['sell']) * D('0.999') - fee
    assert D('.42') <= principal < debit <= D('.62')
    assert (debit, credit, credit - debit) == tuple(D(row[k]) for k in ('debit', 'credit', 'net'))
    return credit - debit


def calendar(key, ledger, passive, picks):
    window, feed, m = key
    start = START[window]
    a, b = (data[key][''] for data in ledger['Accounts'])
    rev, alt = (data[key] for data in ledger['Reviews'])
    sales, ref = (data[key] for data in ledger['Sales'])
    equal(a, b, 'cash sales passive no_best no_asset missing unresolved drawdown positive stops extensions')
    assert a['top'] == b['best_asset']
    assert D(b['outstanding_debit']) == D(a['missing']) == D(a['unresolved']) == 0
    assert passive['symbol'] == 'SOL' and passive['reason'] == 'time'
    assert datetime.fromisoformat(passive['decision']) == start
    assert datetime.fromisoformat(passive['entry']) == start + ONE
    assert datetime.fromisoformat(passive['exit']) == END - ONE
    assert D(8) + charges(passive, m) == D(passive['settled']) == D(a['passive'])
    clock = [(start + i * ONE).strftime('%Y-%m-%dT%H:%MZ') for i in range(0, (END - start) // ONE, 6)]
    assert list(rev) == clock and rev.keys() == alt.keys()
    assert sales.keys() == ref.keys() == {t for t in rev if rev[t]['status'] == 'bought'}
    counts, states = Counter(), Counter()
    totals = defaultdict(D)
    peak = cash = D(8)
    best = draw = gross = D(0)
    wins = stops = 0
    busy = start - ONE
    for t in clock:
        d = datetime.fromisoformat(t)
        r, u = rev[t], alt[t]
        assert r['symbol'] == u['symbol'] == picks[t][FEEDS.index(feed)]
        flag = r['status']
        assert flag == u['status']
        states[flag] += 1
        if not r['symbol']:
            assert flag == 'blank'
        elif d <= busy:
            assert flag == 'busy'
        elif d + 25 * ONE >= END:
            assert flag == 'late'
        else:
            assert flag in ('close', 'open', 'bought')
        if flag != 'bought':
            continue
        x, y = sales[t], ref[t]
        assert x['symbol'] == r['symbol']
        assert all(x[f] == y[f] for f in ('symbol', 'entry', 'exit', 'reason'))
        equal(x, y, 'units buy sell debit credit net settled extended cap')
        assert D(x['extended']) == 0 and D(x['cap']) == min(D('.62'), cash / 10)
        assert D(x['debit']) <= D(x['cap'])
        entry, busy = map(datetime.fromisoformat, (x['entry'], x['exit']))
        assert entry == d + ONE and entry <= busy <= entry + 24 * ONE < END
        assert x['reason'] == 'stop' or (x['reason'] == 'time' and busy == entry + 24 * ONE)
        net = charges(x, m)
        cash += net
        assert cash == D(x['settled'])
        best = max(net, best)
        peak = max(cash, peak)
        draw = max(draw, peak - cash)
        gross += D(x['gross'])
        counts[x['symbol']] += 1
        totals[x['symbol']] += net
        wins += net > 0
        stops += x['reason'] == 'stop'
    highest = min(totals, key=lambda s: (-totals[s], s))
    top = highest if totals[highest] > 0 else ''
    top_net = totals.get(top, D(0))
    assert a['top'] == top and D(b['asset_net']) == top_net
    assert (cash, cash - best, cash - top_net) == tuple(D(a[n]) for n in ('cash', 'no_best', 'no_asset'))
    assert D(b['best_sale']) == best and D(a['no_zec']) == cash - totals.get('ZEC', D(0))
    assert (draw, gross, gross + 8 - cash) == tuple(D(a[n]) for n in ('drawdown', 'gross', 'cost'))
    assert (wins, stops, 0) == tuple(int(a[n]) for n in ('positive', 'stops', 'extensions'))
    assert len(rev) == int(b['reviews']) and len(sales) == int(a['sales']) == states['bought']
    assert all(states[f] == int(b[f]) for f in ('blank', 'busy', 'late'))
    assert all(states[f] == int(a['refused_' + f]) == int(b['failed_' + f]) for f in ('close', 'open'))
    most = min(counts, key=lambda s: (-counts[s], s))
    return dict(window=window, feed=feed, micro=m,
                **{s: a[s] for s in 'sales cash passive no_best no_asset top missing unresolved'.split()},
                top_count=counts[top], max_count=counts[most], top_net=top_net, max_asset=most,
                highest_asset=highest, highest_count=counts[highest], highest_net=totals[highest], reviews=len(rev))


def main():
    first, second, link, picks = pin()
    ledger = {}
    for kind in ('Accounts', 'Sales', 'Reviews'):
        a, n = matched(P, kind)
        b, m = matched(C, kind)
        assert n == m == link[kind.lower()] == first['sizes'][kind] == second['rows'][kind + '.csv']
        ledger[kind] = a, b
    holds = list(rows(C / 'Passive.csv'))
    passive = {(r['window'], r['execution'], r['micro']): r for r in holds}
    assert set(passive) == set(KEYS) and len(holds) == len(KEYS)
    results = [calendar(k, ledger, passive[k], picks) for k in KEYS]
    out = io.StringIO(newline='')
    writer = csv.DictWriter(out, fieldnames=list(results[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(results)
    saved = HERE / 'Controls.csv'
    expected = out.getvalue().encode('utf-8')
    if sys.argv[1:] == ['--save'] and not saved.exists():
        with saved.open('xb') as f:
            f.write(expected)
    assert saved.read_bytes() == expected
    print(out.getvalue())
    print('accounts', len(results), 'sales', sum(int(r['sales']) for r in results),
          'reviews', sum(r['reviews'] for r in results), 'sha256', hashlib.sha256(expected).hexdigest())


if __name__ == '__main__':
    main()
