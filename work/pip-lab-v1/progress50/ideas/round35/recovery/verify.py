"""Check original records only. No new price calculation or account replay."""
from collections import Counter, defaultdict
from datetime import datetime as dt, timedelta
from decimal import Decimal as D, getcontext
from pathlib import Path
import csv
import hashlib
import io
import json
import sys

if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError('Use Python 3.12 -B -I -S')
getcontext().prec = 50
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
H = timedelta(hours=1)
START = {'full': dt.fromisoformat('2025-08-01T00:00Z'), 'restart': dt.fromisoformat('2026-08-01T00:00Z')}
END = dt.fromisoformat('2026-12-01T00:00Z')
FEEDS = ('kucoin','binance')
FEES = ('0','200')
PINS = {}


def read(name, pin):
    assert PINS.setdefault(name, pin) == pin
    data = (ROOT/name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == pin, name
    return data


def load(name, pin):
    return json.loads(read(name, pin))


def rows(name, pin):
    return csv.DictReader(io.StringIO(read(name,pin).decode('utf8')), strict=True)


def inputs():
    read('ideas/round35/Plan.md','db41eb07bb98961b8c495f9df7e834b2f15f871f6d47cdd0a67b79103bdea164')
    p = 'robustness/round29/'
    certified = load(p+'Checks.json','5226bc292adcc335a3e018da485f9c296e7d212a915b1b6092aa913130128e22')
    check = load(p+'median_day/Check.json',certified['check'])
    prices = load(p+'Prices.json', certified['prices'])
    assert check['checked'] == prices['origin']['new']
    assert prices['cap'] == '0.62' and prices['missing'] == prices['unresolved'] == 0
    read(p+'Scope.md', prices['scope'])
    read(p+'opportunities.py', prices['program'])
    for name, digest in prices['inputs'].items():
        read(name, digest)
    agreement = load('source/Agreement.json',certified['source'])
    primary = load('source/Receipt.json',agreement['primary'])
    costs = load('source/Cost-inputs.json',primary['inputs'])
    for name, digest in costs.items():
        read(name,digest)
    continuation = load('continuation/Agreement.json',costs['continuation/Agreement.json'])
    proof = load('continuation/Receipt.json',continuation['operator'])
    fixed = load('continuation/Inputs.json',proof['seal'])
    for name, digest in fixed['frozen'].items():
        read(name, digest)
    frozen = load('Freeze.json','31a48aefb172039aa6f77c2d473c9c885425346024171987ef25bfe3192399d2')
    for name, digest in frozen['shared'].items():
        read(name, digest)
    for name in ('runs/brief29/margin/check.py','teams/quantity_hold/Rules.json'):
        read('../'+name,frozen['sources'][name])
    read('../teams/quantity_hold/replay.py','361d571f590a83d4176f49261c1df246f770e059528aa49a40a4c421262bb7f4')
    rules = load('../teams/quantity_hold/Rules.json',frozen['sources']['teams/quantity_hold/Rules.json'])
    choices = load('source/Choices.json',costs['source/Choices.json'])
    picks = {}
    for i,row in zip(range((END-START['full'])//(6*H)),rows('source/Picks.csv',choices['files']['Picks.csv']),strict=True):
        d = START['full'] + i*6*H
        assert row['decision'] == d.strftime('%Y-%m-%dT%H:%MZ')
        picks[row['decision']] = row
    return prices, rules, picks, primary, agreement


def check_amounts(r, rules):
    q, buy, sell = (D(r[k]) for k in ('units','buy','sell'))
    rule = {k:D(v) for k,v in rules[r['symbol']].items()}
    fee = D(r['micro'])/1000000
    assert rule['minimum'] <= q <= rule['maximum'] and q % rule['step'] == 0
    for px in (buy,sell):
        assert px % rule['tick'] == 0
        assert max(rule['quote_min'],rule['min_funds']) <= q*px <= rule['quote_max']
    debit = q*buy*D('1.001') + fee
    assert D('.42') <= q*buy < debit <= D('.62') < debit + rule['step']*buy*D('1.001')
    assert debit == D(r['debit'])
    assert D(r['credit']) == q*sell*D('.999') - fee
    assert D(r['credit']) - debit == D(r['net'])


def check_calendar(prices, rules, picks):
    expected = {(f,m,t,r[f]) for t,r in picks.items() if dt.fromisoformat(t)+25*H < END
                for f in FEEDS if r[f] for m in FEES}
    actual, counts, status = {}, defaultdict(Counter), Counter()
    for r in rows('robustness/round29/Opportunities.csv',prices['table']):
        key = f,m,t,s = tuple(r[k] for k in ('feed','micro','decision','symbol'))
        assert key in expected and key not in actual
        actual[key] = r
        d = dt.fromisoformat(t)
        why = r['status']
        status[why] += 1
        if why == 'ok':
            check_amounts(r, rules)
            x = dt.fromisoformat(r['exit'])
            assert dt.fromisoformat(r['entry']) == d + H and d+H <= x <= d+25*H < END
            assert r['reason'] == ('time' if x == d+25*H else 'stop')
            stage = ('stop_through_D6' if x <= d+6*H else 'stop_D7' if x == d+7*H else
                     'stop_D8' if x == d+8*H else 'stop_later' if x < d+25*H else 'daily_expiry')
        else:
            assert why in ('close','open') and not any(r[k] for k in 'entry exit reason units buy sell debit credit net gross'.split())
        for w, start in START.items():
            if d >= start:
                c = counts[w,f,m]
                c['possible'] += 1
                c[why] += 1
                if why == 'ok':
                    c[stage] += 1
    assert actual.keys() == expected and len(actual) == prices['size'] and status == prices['statuses']
    return actual, counts


def controls(primary, agreement, picks, quotes, counts, rules):
    prior = 'evidence/round21/calculator/'
    other = load(prior+'Receipt.json',agreement['secondary'])['outputs']
    def index(records, mode):
        out = {}
        for r in records:
            if mode == 'daily' and (r['mode'] != 'daily' or r['signal'] != r['execution']):
                continue
            path = r['window'],r.get('feed',r.get('execution')),r['micro']
            assert path in counts and path not in out
            out[path] = r
        assert out.keys() == counts.keys()
        return out
    base = index(rows('source/Accounts.csv',primary['files']['Accounts.csv']),'daily')
    secondary = index(rows(prior+'Accounts.csv',other['Accounts.csv']),'daily')
    passive = index(rows(prior+'Passive.csv',other['Passive.csv']),'passive')
    original = index(rows('ideas/round25/recovery/Controls.csv',
                          '641211d7594e5facc77e49d202deb71935aa1184defd9880ce69282ad48c39cd'),'control')
    seen, bought = set(), set()
    for r in rows('source/Reviews.csv',primary['files']['Reviews.csv']):
        if r['mode'] != 'daily' or r['signal'] != r['execution']:
            continue
        path = w,f,m = r['window'], r['execution'], r['micro']
        t = r['decision']
        assert (path,t) not in seen and r['symbol'] == picks[t][f]
        seen.add((path,t))
        if r['status'] not in ('bought','open','close'):
            continue
        q = quotes[f,m,t,r['symbol']]
        assert q['status'] == ('ok' if r['status']=='bought' else r['status'])
        if r['status'] == 'bought':
            bought.add((path,t,r['symbol']))
        counts[path]['prior_'+r['status']] += 1
    assert len(seen) == 9744 and len(bought) == 949
    for r in rows('source/Sales.csv',primary['files']['Sales.csv']):
        if r['mode'] != 'daily' or r['signal'] != r['execution']:
            continue
        path = w,f,m = r['window'], r['execution'], r['micro']
        bought.remove((path,r['decision'],r['symbol']))
        q = quotes[f,m,r['decision'],r['symbol']]
        assert q['status'] == 'ok' and D(r['cap']) == D('.62')
        assert all(q[k] == r[k] for k in ('entry','exit','reason'))
        assert all(D(q[k]) == D(r[k]) for k in 'units buy sell debit credit net gross'.split())
        counts[path]['joined_sales'] += 1
    assert not bought
    for path,c in counts.items():
        for field in ('sales','cash','passive','missing','unresolved'):
            assert D(base[path][field]) == D(secondary[path][field]) == D(original[path][field])
        a, p = base[path], passive[path]
        assert a['missing'] == a['unresolved'] == '0'
        assert c['joined_sales'] == c['prior_bought'] == int(a['sales'])
        assert c['prior_close'] == int(a['refused_close']) and c['prior_open'] == int(a['refused_open'])
        assert p['symbol'] == 'SOL' and D(p['settled']) == D(a['passive'])
        assert dt.fromisoformat(p['entry']) == START[path[0]]+H and dt.fromisoformat(p['exit']) == END-H
        check_amounts(p,rules)
        c['daily_cash'],c['passive_SOL'] = a['cash'],a['passive']


prices, rules, picks, primary, agreement = inputs()
quotes, counts = check_calendar(prices, rules, picks)
controls(primary, agreement, picks, quotes, counts, rules)
assert len(counts) == 8
fields = 'possible ok close open stop_through_D6 stop_D7 stop_D8 stop_later daily_expiry joined_sales prior_close prior_open daily_cash passive_SOL'.split()
text = io.StringIO(newline='')
writer = csv.writer(text,lineterminator='\n')
writer.writerow(['window','feed','micro',*fields])
for k,c in sorted(counts.items()):
    writer.writerow([*k,*(c[f] for f in fields)])
print(text.getvalue())
for name, content in [('Reuse.csv', text.getvalue()),('Pins.json',json.dumps(PINS,indent=2,sort_keys=True)+'\n')]:
    path = HERE/name
    if sys.argv[1:] == ['--save'] and not path.exists():
        with path.open('xb') as f:
            f.write(content.encode())
    if path.exists():
        assert path.read_bytes() == content.encode()
