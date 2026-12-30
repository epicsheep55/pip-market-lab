"""Reconcile released lookup keys with the sealed possible gaps. Never replay accounts."""
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import datetime as dt, timedelta
from decimal import Decimal as D
from pathlib import Path
import csv
import hashlib
import io
import json
import sys

if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError('Use Python 3.12 -B -I -S')
HERE = Path(__file__).resolve().parent
PRIMARY = HERE.parent/'retest'
FREEZE = '318747456e96b3edf965fb15033663db76fca17447c66cc47e52ff3d74b4f411'
RECEIPT = 'aa6e9c377cfb4596c7b04544bf40f4f5a837538cd7a53b4427110903aef9a475'
START = {'full': dt.fromisoformat('2025-08-01T00:00Z'), 'restart': dt.fromisoformat('2026-08-01T00:00Z')}
END = dt.fromisoformat('2026-12-01T00:00Z')
H = timedelta(hours=1)


def read(path, pin):
    b = path.read_bytes()
    assert hashlib.sha256(b).hexdigest() == pin, path
    return b


freeze = json.loads(read(HERE.parent/'Freeze.json', FREEZE))
receipt = json.loads(read(PRIMARY/'Receipt.json', RECEIPT))
assert receipt['parent'] == FREEZE and not receipt['problems']
assert receipt['schedule'] == freeze['schedule']
files = dict(receipt['files'])
files.update({'New.csv': receipt['new_hash'], 'Usage.csv': receipt['usage_hash']})


def rows(name):
    if name in files:
        b = read(PRIMARY/name, files[name])
    else:
        b = read(HERE/name, freeze['inputs']['ideas/round37/recovery/'+name])
    return csv.DictReader(io.StringIO(b.decode('utf-8-sig')), strict=True)


def case(r):
    return r['window'], r['feed'], r['micro']


def key(r):
    return r['feed'], r['micro'], r['decision'], r['symbol'], D(r.get('cap','.62'))


def terms(r):
    return (r['entry'],r['exit'],r['reason'],
            *(D(r[k]) for k in ('units','buy','sell','debit','credit','net','gross')))


coverage = {case(r):r for r in rows('Coverage.csv')}
gaps = set()
for r in rows('Gaps.csv'):
    assert key(r) not in gaps and D(r['cap']) == D('.62')
    gaps.add(key(r))
fresh = {}
for r in rows('New.csv'):
    k = key(r)
    assert k in gaps and k not in fresh
    assert r['status'] in ('ok','open','close')
    if r['status'] != 'ok':
        assert not any(r[f] for f in 'entry exit reason units buy sell debit credit net gross'.split())
    fresh[k] = r
assert len(fresh) == receipt['new_keys']

positions, cash, entries = defaultdict(list), defaultdict(list), defaultdict(list)
sales, distinct = {}, {}
for r in rows('Sales.csv'):
    k, a = key(r), case(r)
    assert (a,k) not in sales and k[-1] == D('.62')
    assert not positions[a] or positions[a][-1] < r['decision']
    assert dt.fromisoformat(r['entry']) == dt.fromisoformat(r['decision']) + H
    end = dt.fromisoformat(r['exit'])
    assert dt.fromisoformat(r['entry']) <= end <= dt.fromisoformat(r['entry']) + 24*H < END
    assert r['reason'] == ('time' if end == dt.fromisoformat(r['entry']) + 24*H else 'stop')
    fee = D(r['micro']) / 1000000
    principal = D(r['buy'])*D(r['units'])
    assert D('.42') <= principal < D(r['debit']) <= k[-1]
    assert D(r['debit']) == principal*D('1.001') + fee
    assert D(r['credit']) == D(r['sell'])*D(r['units'])*D('.999') - fee
    assert r['net'] and D(r['credit']) - D(r['debit']) == D(r['net'])
    assert distinct.setdefault(k,terms(r)) == terms(r)
    if k in fresh:
        assert terms(r) == terms(fresh[k])
    positions[a].append(r['exit'])
    entries[a].append(r['entry'])
    cash[a].append(D(r['settled']))
    sales[a,k] = r
assert len(sales) == receipt['sizes']['Sales']

reviews, eligible, visits = {}, defaultdict(set), Counter()
for r in rows('Reviews.csv'):
    k, a = key(r), case(r)
    d = dt.fromisoformat(r['decision'])
    assert d == START[a[0]] + 6*visits[a]*H
    visits[a] += 1
    if r['symbol'] and d + 25*H < END:
        assert k not in eligible[a]
        eligible[a].add(k)
    assert ((a,k) in sales) == (r['status'] == 'bought')
    if r['used']:
        assert r['status'] in ('bought','open','close') and k in eligible[a]
        assert (a,k) not in reviews
        reviews[a,k] = r
    else:
        assert r['status'] in ('blank','busy','late')
assert sum(visits.values()) == receipt['sizes']['Reviews']
for a,r in coverage.items():
    assert visits[a] == (END-START[a[0]])//(6*H)
    assert len(eligible[a]) == int(r['in_horizon'])
    assert len(eligible[a]&gaps) == int(r['potential_gaps'])
    assert len(eligible[a]-gaps) == int(r['unique_match'])
all_choices = set.union(*eligible.values())
assert gaps <= all_choices

counts, origins = Counter(), Counter()
used, computed, statuses, categories = set(), set(), {}, {}
low = []
for r in rows('Usage.csv'):
    a, k = case(r), key(r)
    review = reviews.pop((a,k))
    assert r['used'] == review['used']
    assert r['status'] == ('ok' if review['status']=='bought' else review['status'])
    assert k[-1] == D('.62')
    i = bisect_left(positions[a],r['decision'])
    assert i == bisect_left(entries[a],r['decision'])
    assert i == len(positions[a]) or positions[a][i] != r['decision']
    before = cash[a][i-1] if i else D(8)
    assert before / 10 >= k[-1]
    low.append((before,a,r['decision']))
    stock, shared = r['stock_prior']=='1',r['shared_prior']=='1'
    assert (stock or shared) == (k not in gaps)
    if shared:
        assert r['shared_origin']
        origins[r['shared_origin']] += 1
    assert (r['repeated']=='1') == (k in statuses)
    assert (r['calculated']=='1') == (r['used']=='computed')
    if k in gaps:
        assert fresh[k]['status'] == r['status']
        if k not in computed:
            assert r['used']=='computed' and r['window']==fresh[k]['window']
            computed.add(k)
        else:
            assert r['used']=='shared_day'
    else:
        assert r['used'] not in ('computed','shared_day')
        assert stock or (r['used']=='opportunity' and r['shared_origin']=='new')
    assert statuses.setdefault(k,r['status']) == r['status']
    source = 'stock' if stock else 'supplemental' if shared else 'new'
    assert categories.setdefault(k,source)==source
    assert (a,k) not in used
    used.add((a,k))
    counts[r['used']] += 1
assert not reviews and computed == fresh.keys() and len(used) == receipt['usage_rows']
assert counts == receipt['pricing'] and origins == receipt['reused_shared_origins']
assert distinct.keys() == {k for k,v in statuses.items() if v=='ok'}
accounts = set()
for r in rows('Accounts.csv'):
    a = case(r)
    assert a in coverage and a not in accounts
    accounts.add(a)
    assert len(positions[a]) == int(r['sales']) and not (int(r['unresolved']) or int(r['missing']))
    assert D(r['outstanding_debit']) == 0 and not r['problem']
    assert (cash[a][-1] if cash[a] else D(8)) == D(r['cash'])
    assert int(r['refused_close']) == sum(statuses[k]=='close' for path,k in used if path==a)
    assert int(r['refused_open']) == sum(statuses[k]=='open' for path,k in used if path==a)
assert accounts == coverage.keys()

stream = io.StringIO(newline='')
w = csv.writer(stream, lineterminator='\n')
w.writerow(('source','possible','lookups','repeat_keys','restart_only','unique_used','funded','refused_close','refused_open','unused'))
for label in ('stock','supplemental','new','all'):
    pool = {k for k,c in categories.items() if c==label or label=='all'}
    full, restart = ({k for a,k in used if k in pool and a[0]==window} for window in START)
    assert full|restart == pool
    stat = Counter(statuses[k] for k in pool)
    possible = dict(stock=sum(int(r['stock_match']) for a,r in coverage.items() if a[0]=='full'),
                    supplemental=sum(int(r['PIP337_added']) for a,r in coverage.items() if a[0]=='full'),
                    new=len(gaps), all=len(all_choices))[label]
    w.writerow((label,possible,len(full)+len(restart),len(full&restart),len(restart-full),len(pool),
                stat['ok'],stat['close'],stat['open'],possible-len(pool)))
out = HERE/'Realized.csv'
if sys.argv[1:] == ['--save'] and not out.exists():
    with out.open('xb') as f:
        f.write(stream.getvalue().encode())
if out.exists():
    assert out.read_bytes() == stream.getvalue().encode()
print(stream.getvalue())
print('Minimum released settled balance before lookup', min(low))
