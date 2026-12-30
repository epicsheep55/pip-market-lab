"""Reconcile one primary study with independent arithmetic and its frozen controls.

No market loaders are called here. A discrepancy prevents publication.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product
from pathlib import Path
import runpy
import json
import sys

HERE = Path(__file__).resolve().parent
helpers = runpy.run_path(str(HERE / 'freeze.py'))
sha, read, pack, save, freeze = (helpers[n] for n in ['sha','read','pack','save','freeze'])
SOURCE = helpers['SOURCE']
SEALED = '9b2ff20845193e0fbb29b409779136c4395d72d9430372c456851908b64f60de'
CONTROL = '641211d7594e5facc77e49d202deb71935aa1184defd9880ce69282ad48c39cd'
CASES = list(product(('full','restart'), ('kucoin','binance'), ('0','200')))
H = timedelta(hours=1)
END = datetime(2026,12,1)
KEY = ('window','feed','micro')
FIELDS = {
    'Accounts': 'sales cash passive no_best no_asset top missing unresolved control positive stops gross cost drawdown',
    'Reviews': 'decision symbol status',
    'Sales': 'decision symbol entry exit reason units buy sell debit credit net gross settled cap',
}
STRINGS = {'symbol','top','status','decision','entry','exit','reason'}


def stamp(s):
    return datetime.strptime(s, '%Y-%m-%dT%H:00Z')


def key(row):
    return tuple(row[name] for name in KEY)


def records(owner, name):
    fields = FIELDS[name].split()
    out = defaultdict(dict)
    for raw in read(HERE / owner / (name+'.csv')):
        k, t = key(raw), raw.get('decision','')
        assert k in CASES and t not in out[k], (name, owner, k, t)
        row = {f: raw[f] if f in STRINGS else D(raw[f]) for f in fields}
        assert all(x.is_finite() for x in row.values() if isinstance(x,D))
        out[k][t] = row
    assert set(out) == set(CASES)
    return out


def match(name):
    prim, second = (records(o,name) for o in ['retest','critic'])
    for case in CASES:
        first, other = prim[case],second[case]
        assert first.keys() == other.keys(), (name,case,sorted(first.keys() ^ other.keys())[:4])
        for t in first:
            for field, val in first[t].items():
                assert val == other[t][field], (name,case,t,field,val,other[t][field])
    return prim


def audit(case, tables, picks, ctrl, prior):
    window, feed, fee = case
    account, = tables['Accounts'][case].values()
    sales = tables['Sales'][case]
    reviews = tables['Reviews'][case]
    start = datetime(2025 if window=='full' else 2026,8,1)
    calendar = [row for row in picks if stamp(row['decision']) >= start]
    assert len(calendar) == len(reviews) == (END-start).days*4
    assert account['missing'] == account['unresolved'] == 0
    assert account['passive'] == D(ctrl['passive']) and account['control'] == D(ctrl['cash'])
    charge = D(fee) / 1000000
    history, pending = [], None
    available = peak = D(8)
    gross = gain = draw = D(0)
    counts, by_symbol = Counter(), defaultdict(D)
    shared = 0
    # Make the money unavailable from the purchase until the exit has passed.
    for pick in calendar + [dict(decision='2026-12-01T00:00Z')]:
        time = pick['decision']
        d = stamp(time)
        if pending is not None and stamp(pending['exit']) < d:
            available += pending['credit']
            assert available == pending['settled']
            peak = max(peak,available)
            draw = max(draw,peak-available)
            pending = None
        if d == END:
            assert pending is None
            break
        entry = d + H
        symbol = pick[feed]
        observed = reviews[time]
        status = observed['status']
        assert observed['symbol'] == symbol
        used = sum((v for t,s,v in history if s==symbol and entry-168*H<t<entry),D(0))
        possible = ('blank' if not symbol else 'busy' if pending else
                    'late' if entry+24*H>=END else 'budget' if used+D('.42')>D('.62') else None)
        if possible:
            assert status == possible, (case,time,possible,status)
        else:
            assert status in ('close','open','bought')
        counts[status] += 1
        assert (time in sales) == (status == 'bought')
        if status != 'bought':
            continue
        trade = sales[time]
        assert trade['symbol'] == symbol and stamp(trade['entry']) == entry
        end = stamp(trade['exit'])
        assert entry <= end <= entry+24*H < END
        assert trade['reason'] == ('time' if end == entry+24*H else 'stop')
        assert trade['units']>0 and trade['buy']>0 and trade['sell']>0
        principal = trade['units'] * trade['buy']
        debit = trade['debit']
        credit = trade['credit']
        assert principal * D('1.001') + charge == debit
        assert trade['units'] * trade['sell'] * D('.999') - charge == credit
        assert D('.42') <= principal < debit <= trade['cap'] == min(available/10,D('.62'))
        assert used + debit <= D('.62') and D(0) < credit
        assert credit-debit == trade['net'] <= trade['gross']
        available -= debit
        assert available >= 0
        history.append((entry,symbol,debit))
        pending = trade
        by_symbol[symbol] += trade['net']
        gross += trade['gross']
        gain += trade['net']
        old = prior.get((case,time,symbol))
        if old and D(old['cap']) == trade['cap']:
            for field in ('entry','exit','reason','units','buy','sell','debit','credit','net','gross'):
                assert trade[field] == (old[field] if field in STRINGS else D(old[field])), (case,time,field)
            shared += 1
    assert len(sales) == counts['bought'] == account['sales'] == len(history)
    assert available == 8+sum(by_symbol.values()) == account['cash'] == 8+gain
    assert gross == account['gross'] and account['cost'] == gross-gain
    assert account['drawdown'] == draw
    assert account['positive'] == sum(x['net'] > 0 for x in sales.values())
    assert account['stops'] == sum(x['reason']=='stop' for x in sales.values())
    best = max([D(0)] + [x['net'] for x in sales.values()])
    top = max([D(0)] + list(by_symbol.values()))
    top_name = min((s for s,x in by_symbol.items() if x==top and top>0), default='')
    assert account['top'] == top_name
    assert available-best == account['no_best'] and available-top == account['no_asset']
    tests = dict(above_cash=available>8, above_daily=available>account['control'],
                 above_passive=available>account['passive'])
    if window == 'full':
        tests.update(sales=len(sales)>=100, no_best=available-best>8, no_asset=available-top>8)
    return dict(counts=dict(counts), common_daily_lots=shared, tests=tests)


def reconcile(create=False):
    assert freeze() == SEALED
    assert sha(HERE/'recovery/Controls.csv') == CONTROL
    critic_pin = sha(HERE/'critic/Frozen.json')
    assert critic_pin == 'c5ce3eccf7b9bab8203962638aa996b671691752f16b70b25ff883fc9ad6d560'
    assert sha(HERE/'critic/check.py') == '32b99786e4cd71670de07eb42bf6cc2de9db7fa1fb1e3706818f1c358e3be892'
    receipt = HERE/'retest/Receipt.json'
    assert sha(receipt) == '2dc52164739edb17884daf14fa412b2268ac787dfc23df54cb8cbf2ca16e8c6e'
    primary = json.loads(receipt.read_bytes())
    assert primary['parent'] == SEALED and primary['freeze'] == sha(HERE/'retest/Freeze.json')
    assert not primary['problems']
    assert set(primary['files']) == {name+'.csv' for name in FIELDS}
    for name, digest in primary['files'].items():
        assert sha(HERE/'retest'/name) == digest
    for name, digest in json.loads((HERE/'retest/Freeze.json').read_bytes()).items():
        assert sha(helpers['LAB']/name) == digest
    controls = {key(r): r for r in read(HERE/'recovery/Controls.csv')}
    assert set(controls) == set(CASES)
    prior = {}
    for row in read(SOURCE/'Sales.csv'):
        if row['mode'] != 'daily' or row['signal']!=row['execution']:
            continue
        case = (row['window'],row['signal'],row['micro'])
        ident = (case,row['decision'],row['symbol'])
        assert ident not in prior
        prior[ident] = row
    assert len(prior) == primary['controls']['sales']
    tables = {name:match(name) for name in FIELDS}
    sizes = {name:sum(map(len,t.values())) for name,t in tables.items()}
    assert sizes == primary['sizes']
    picks = read(SOURCE/'Picks.csv')
    summary = {}
    for case in CASES:
        joined = '|'.join(case)
        result = audit(case,tables,picks,controls[case],prior)
        originals = primary['gates'][joined]
        comparison = dict(above_cash='cash', above_daily='control', above_passive='passive')
        assert originals['complete']
        for field, expected in result['tests'].items():
            assert originals[comparison.get(field,field)] == expected
        full, = tables['Accounts'][case].values()
        row, = (r for r in read(HERE/'retest/Accounts.csv') if key(r)==case)
        assert D(row['remaining_cash']) == full['cash'] and D(row['outstanding_debit']) == 0
        assert not row['problem']
        counts = result['counts']
        for field, status in [('budget','budget'),('refused_close','close'),('refused_open','open')]:
            assert int(row[field]) == counts.get(status,0)
        assert full['cash'] - sum(x['net'] for x in tables['Sales'][case].values()
                                  if x['symbol']=='ZEC') == D(row['no_zec'])
        summary[joined] = result
    passed = all(all(r['tests'].values()) for r in summary.values())
    assert primary['numerical_pass'] == passed
    copies = {name:(HERE/'retest'/name).read_bytes() for name in primary['files']}
    info = dict(accepted_for_live_use=False, new_quote_pairs=0, passed=passed,
                freeze=SEALED, controls=CONTROL, primary=sha(receipt), critic_freeze=critic_pin,
                critic={name:sha(HERE/'critic'/name) for name in copies},
                program=sha(HERE/'check.py'), verified=sizes,
                comparisons=summary, files=primary['files'])
    for name, raw in copies.items():
        assert save(name,raw,create) == primary['files'][name]
    print('Agreement.json',save('Agreement.json',pack(info),create))
    print(sizes,'passed',passed)
    return info


if __name__ == '__main__':
    assert sys.argv[1:] in ([], ['create'])
    reconcile(bool(sys.argv[1:]))
