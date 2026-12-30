"""Attribute pre-existing plurality sales to disjoint blocks, without replaying decisions."""
import csv, hashlib, io, sys
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal as D, getcontext
from pathlib import Path

assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
here = Path(__file__).resolve().parent
evidence = here.parents[1]
r5 = evidence/'round5/calculator'
r7 = evidence/'round7/calculator'

def pinned(p, sha):
    raw = p.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == sha
    return raw

def read(name, sha):
    raw = pinned(r7/name, sha)
    return list(csv.DictReader(io.StringIO(raw.decode('utf-8')), strict=True))

sales = read('Sales.csv', 'ef86d0ac39c5fa4a1c58319a71e71eed22a3c998077926cf3c309c9ec3151735')
accounts = read('Accounts.csv', 'a9fcbe58488217157624d3057717534b9ae455defd27beb7358318ca3badcf4c')
choices = read('Choices.csv', '2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200')
pinned(r5/'replay.py', '0ba543957918903dc316937c9ed66da9c8c4888a21cd5322abf40ecf7b07f063')
sys.path.insert(0, str(r5))
import replay
assert Path(replay.__file__).resolve() == r5/'replay.py'
rules, tapes = replay.get_inputs()  # only retrieve frozen price inputs
getcontext().prec = 50
hour = timedelta(hours=1)
parse = datetime.fromisoformat

def check_sale(t, period, extra, cash, previous, schedule):
    s = t['symbol']
    assert schedule[t['decision']] == s
    d, e, x = (parse(t[k]) for k in ('decision','entry','exit'))
    assert previous < d and d + hour == e <= x <= e + 24*hour
    assert t['reason'] == ('time' if x == e + 24*hour else 'stop')
    epoch = replay.archive.T0 if period == 'early' else replay.c.EPOCH
    def opening(dt):
        h, rem = divmod(int(dt.timestamp()) - epoch, 3600)
        assert h >= 0 and rem == 0
        bar = tapes[period][s][h]
        assert bar is not None
        return bar.opening
    raw_in, raw_out = opening(e), opening(x)
    q, buy, sell = (D(t[k]) for k in ('units','buy','sell'))
    if t['reason'] == 'stop':
        raw_out = min(raw_out, D('.85')*buy)
    tick = rules[s]['tick']
    assert buy - tick < raw_in*D('1.001') <= buy and sell <= raw_out*D('.999') < sell + tick
    assert buy % tick == sell % tick == 0 and q > 0
    debit, credit = q*buy*D('1.001') + extra, q*sell*D('.999') - extra
    assert [debit,credit] == [D(t['debit']),D(t['credit'])]
    assert D('.42') <= q*buy < debit <= min(D('.62'),cash/10)
    net = credit - debit
    assert net == D(t['net']) and cash + net == D(t['settled'])
    t.update(gross=q*(raw_out-raw_in), commission=q*(buy+sell)*D('.001'),
             fixed=2*extra, adverse_ticks=q*(buy-raw_in+raw_out-sell), profit=net)
    assert t['gross'] - net == t['commission'] + t['fixed'] + t['adverse_ticks']
    return cash + net, x

def group(period, micro, block, trades, offset, start_cash, first_review):
    totals = {k: sum((r[k] for r in trades), D(0))
              for k in ('gross','commission','fixed','adverse_ticks','profit')}
    net = totals['profit']
    expenses = totals['commission'] + totals['fixed'] + totals['adverse_ticks']
    assert net == totals['gross'] - expenses
    coins = Counter()
    for t in trades:
        coins[t['symbol']] += t['profit']
    top = min((s for s in coins if coins[s] > 0), key=lambda s: (-coins[s],s), default='')
    best = max((t['profit'] for t in trades if t['profit'] > 0), default=D(0))
    d = trades[0]['decision'] if trades else ''
    x = trades[-1]['exit'] if trades else ''
    start = first_review if block == 'first' else d
    elapsed = (parse(x)-parse(start)) // hour if trades else 0
    assert not trades or start_cash + net == D(trades[-1]['settled'])
    return dict(period=period, strategy='plurality', micro=micro, block=block, sales=len(trades),
                first_decision=d, first_exit=trades[0]['exit'] if trades else '', last_exit=x,
                clock_start=start, elapsed_hours=elapsed, gross=totals['gross'], expenses=expenses,
                net=net, positive=sum(t['profit'] > 0 for t in trades), best_sale=best,
                without_best=net-best, best_asset=top, asset_net=coins[top], without_asset=net-coins[top],
                missing=0, unresolved=0, overlap=0, first_ordinal=offset+1 if trades else '',
                last_ordinal=offset+len(trades) if trades else '', start_cash=start_cash,
                end_cash=start_cash+net, commission=totals['commission'], fixed=totals['fixed'],
                adverse_ticks=totals['adverse_ticks'])

def audit(period, micro):
    def wanted(r):
        return r['period'] == period and r['strategy'] == 'plurality' and r['micro'] == micro
    account, = filter(wanted, accounts)
    assert int(account['missing']) == int(account['unresolved']) == 0
    calendar = [r for r in choices if r['period'] == period]
    schedule = {r['decision_utc']:r['plurality'] for r in calendar}
    first = calendar[0]['decision_utc']
    assert len(schedule) == len(calendar) == int(account['reviews'])
    assert all(parse(d) == parse(first)+6*i*hour for i,d in enumerate(schedule))
    ledger = list(filter(wanted, sales))
    n = len(ledger)
    assert n == int(account['sales']) and n >= 200
    cash, previous = D(8), parse(first)-hour
    for t in ledger:
        cash, previous = check_sale(t, period, D(micro)/1000000, cash, previous, schedule)
    assert cash == D(account['cash']) and previous < parse(first)+len(schedule)*6*hour
    ranges = [('first',0,100), ('middle',100,n-100), ('last',n-100,n)]
    seen, result = set(), []
    for name, a, b in ranges:
        subset = ledger[a:b]
        dates = {t['exit'] for t in subset}
        assert len(dates) == len(subset) and seen.isdisjoint(dates)
        seen |= dates
        start_cash = D(ledger[a-1]['settled']) if a else D(8)
        result.append(group(period,micro,name,subset,a,start_cash,first))
    assert len(seen) == n and sum(r['net'] for r in result) == cash-8
    assert sum(r['gross'] for r in result) == cash-8 + D(account['expenses'])
    for field in ('sales','positive','commission','fixed','adverse_ticks','expenses'):
        assert sum(r[field] for r in result) == D(account[field])
    return result

rows = [r for p in ('early','later') for m in ('0','200') for r in audit(p,m)]
out = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]),lineterminator='\n')
out.writeheader()
for r in rows:
    out.writerow({k:format(v.normalize(),'f') if isinstance(v,D) else v for k,v in r.items()})
print(sum(r['sales'] for r in rows), 'sales across', len(rows), 'groups reconciled.', file=sys.stderr)
