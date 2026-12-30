"""PIP-343. Join sealed ledgers by identity. No simulated orders or raw prices."""
import csv
import hashlib
import io
import json
import sys
from bisect import bisect_left
from collections import Counter, defaultdict
from decimal import Decimal as D
from pathlib import Path

if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError("Requires Python 3.12 -B -I -S")

HERE = Path(__file__).resolve().parent
TEAM = HERE.parent
P = TEAM/'retest'
ROOT = HERE.parents[2]
RECEIPT = 'ddad734835e4da5c2b0f1a62456e24a7ae3cc9dc17146fd41aae4191056a9295'
FREEZE = '9d1b1eab1644da15a9179488523e1cd24c36bb5926c7c09c896a0884de767182'


def read(path, digest):
    b = path.read_bytes()
    assert hashlib.sha256(b).hexdigest() == digest, path
    return b


release = json.loads(read(P/'Receipt.json', RECEIPT))
freeze = json.loads(read(TEAM/'Freeze.json', FREEZE))
assert release['parent'] == FREEZE and release['new_keys'] == 0 and not release['problems']
assert release['opportunities'] == freeze['inputs']['robustness/round29/Opportunities.csv']
assert release['schedule'] == freeze['inputs']['ideas/round31/breadth/Choices.csv']
assert not list(csv.DictReader(io.StringIO(read(P/'New.csv', release['new_hash']).decode())))


def records(path):
    digest = (release['files'][path.name] if path.parent == P
              else freeze['inputs'][path.relative_to(ROOT).as_posix()])
    return csv.DictReader(io.StringIO(read(path, digest).decode('utf-8-sig')), strict=True)


def account(r):
    return r['window'], r['feed'], r['micro']


def lot(r):
    return r['feed'], r['micro'], r['decision'], r['symbol'], D(r.get('cap', '.62'))


def save(name, text):
    path = HERE/name
    if sys.argv[1:] == ['--save'] and not path.exists():
        with path.open('xb') as f:
            f.write(text.encode())
    if path.exists():
        assert path.read_bytes() == text.encode()
    print(text)


quotes = {}
by_pair = defaultdict(dict)
for r in records(ROOT/'robustness/round29/Opportunities.csv'):
    k = lot(r)
    assert k not in quotes
    quotes[k] = r
    by_pair[r['feed'], r['decision'], r['symbol']][r['micro']] = r['status']
assert len(quotes) == 3560 and all(set(v) == {'0', '200'} for v in by_pair.values())
mixed, = [k for k, v in by_pair.items() if v['0'] != v['200']]
feed, stamp, coin = mixed
assert by_pair[mixed] == {'0': 'ok', '200': 'open'}
choice, = [r for r in records(TEAM/'breadth/Choices.csv') if r['decision'] == stamp]
assert choice[feed] == coin and choice['window'] == 'full'
shadows = []
for label in ('breadth', 'critic'):
    row, = [r for r in records(TEAM/label/'Ledger.csv') if (r['feed'], r['decision'], r['symbol']) == mixed]
    assert row['keep'] == '1' and row['observe'] == 'refused'
    shadows.append(row)
assert shadows[0] == shadows[1]

sales, exits, entries, balances = {}, defaultdict(list), defaultdict(list), defaultdict(list)
for r in records(P/'Sales.csv'):
    path, k = account(r), lot(r)
    assert (path, k) not in sales and k in quotes
    q = quotes[k]
    assert q['status'] == 'ok' and D(r['cap']) == D('.62')
    assert all(r[f] == q[f] for f in ('entry', 'exit', 'reason'))
    assert all(D(r[f]) == D(q[f]) for f in ('units','buy','sell','debit','credit','net','gross'))
    assert not exits[path] or exits[path][-1] < r['decision']
    sales[path, k] = r
    exits[path].append(r['exit'])
    entries[path].append(r['entry'])
    balances[path].append(D(r['settled']))
assert len(sales) == release['sizes']['Sales']

used = {'full': {}, 'restart': {}}
views, origins, mixed_status = Counter(), Counter(), {}
before = []
for r in records(P/'Reviews.csv'):
    path, k = account(r), lot(r)
    views[path] += 1
    assert ((path, k) in sales) == (r['status'] == 'bought')
    if not r['used']:
        assert r['status'] in ('blank', 'busy', 'late')
        continue
    q = quotes[k]
    assert r['used'] == q['origin'] and r['status'] == ('bought' if q['status'] == 'ok' else q['status'])
    window = used[r['window']]
    assert k not in window
    window[k] = r['status']
    origins[q['origin']] += 1
    i = bisect_left(exits[path], r['decision'])
    assert i == bisect_left(entries[path], r['decision'])
    assert i == len(exits[path]) or exits[path][i] != r['decision']
    cash = balances[path][i-1] if i else D(8)
    assert D('.62') <= cash/10
    before.append((cash, path, r['decision']))
    if (r['feed'], r['decision'], r['symbol']) == mixed:
        mixed_status[r['micro']] = r['status']
assert mixed_status == {'0':'bought', '200':'open'}
assert origins == release['pricing'] == release['shared_origins']
assert sum(views.values()) == release['sizes']['Reviews']
assert len(views) == release['sizes']['Accounts']
assert all(n == (1948 if key[0] == 'full' else 488) for key, n in views.items())
both = used['full'].keys() & used['restart'].keys()
assert all(used['full'][k] == used['restart'][k] for k in both)
unique = used['full'] | used['restart']
assert {k for k, status in unique.items() if status == 'bought'} == {k for _, k in sales}

stream = io.StringIO(newline='')
w = csv.writer(stream, lineterminator='\n')
w.writerow(('origin','available','lookups','repeat_keys','restart_only','unique_used','funded',
            'refused_close','refused_open','unused'))
for group in ('prior', 'new', 'total'):
    subset = {k for k, q in quotes.items() if group == 'total' or (q['origin'] == 'new') == (group == 'new')}
    count = Counter(unique[k] for k in subset & unique.keys())
    lookups = sum(len(subset & v.keys()) for v in used.values())
    assert lookups == count.total() + len(subset & both)
    w.writerow((group,len(subset),lookups,len(subset & both),len(subset & (used['restart'].keys()-both)),
                count.total(),count['bought'],count['close'],count['open'],len(subset)-count.total()))
save('Trace.csv', stream.getvalue())
cash, path, at = min(before)
example = sales[('full', feed, '0'), (feed, '0', stamp, coin, D('.62'))]
detail = dict(freeze=FREEZE, primary=RECEIPT, mixed=shadows[0], funded=mixed_status,
              base_sale={f:example[f] for f in ('entry','exit','units','net')},
              minimum_before_lookup=dict(cash=str(cash), path=path, decision=at))
save('Trace.json', json.dumps(detail, indent=2, sort_keys=True)+'\n')
