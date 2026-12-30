"""Separate PIP-245 check using the recorded order journal and the verified adjusted prices."""
import itertools
import json
from collections import Counter, defaultdict
from decimal import Decimal as D
from pathlib import Path
from reconcile import (HERE, KEY, SCHEDULE, ZERO, UNIT, BASE, MONTHLY, digest, encode,
                       history, records, verify, write)

ROOT = HERE.parent
checks = Counter()
errors = []
worst = defaultdict(lambda: ZERO)


def equal(k, actual, expected):
    checks[k] += 1
    if isinstance(expected, (int,D)):
        delta = abs(D(str(actual))-expected)
        worst[k] = max(worst[k], delta)
        if delta <= (D('1e-11') if k.endswith('max_drawdown') else D('1e-6')):
            return
    elif expected == actual:
        return
    errors.append([current, k, actual, expected])


def key(row):
    return tuple(row[k] for k in KEY[:4])


def segment(rows):
    a = [D(t['paid']) for t in rows]
    b = [D(t['gain']) for t in rows]
    groups = [(k, len(list(g))) for k, g in itertools.groupby(x == MONTHLY for x in a)]
    return dict(months=len(a), full=a.count(MONTHLY), partial=sum(0<x<MONTHLY for x in a),
        zero=a.count(ZERO), closing=D(rows[-1]['closing']) if rows else None,
        full_paid_in_loss=sum(p==MONTHLY and g<0 for p,g in zip(a,b)),
        full_paid_below_gain_goal=sum(p==MONTHLY and g<MONTHLY for p,g in zip(a,b)),
        consecutive=max((n for ok,n in groups if ok), default=0),
        most_missed_in_a_row=max((n for ok,n in groups if not ok), default=0),
        adjacent_pairs=sum(x==y==MONTHLY for x,y in zip(a,a[1:])),
        payment=sum(a,ZERO), gain=sum(b,ZERO), loss_months=sum(x<0 for x in b),
        gain_at_target=sum(x>=MONTHLY for x in b), gap=len(a)*MONTHLY-sum(a,ZERO))


def drawdown(values, base, initial):
    if not values:
        return None
    peak, peak_date, gap, longest, run = base, initial, ZERO, 0, 0
    record = {}
    for day, x in values:
        if x >= peak - D('1e-8'):
            peak, peak_date, run = x, day, 0
        else:
            run += 1
            longest = max(run, longest)
        if 1-x/peak > gap:
            gap = 1-x/peak
            record = dict(peak=peak_date, peak_value=peak, trough=day, trough_value=x, loss=peak-x, recovered='')
        if record and not record['recovered'] and x >= record['peak_value']:
            record['recovered'] = day
    return dict(end_gap=peak-x, max_drawdown=gap, longest_underwater=longest, sessions_underwater_at_end=run, **record)


def check_group(label, row, expected):
    if expected is None:
        equal(label,row,None)
        return
    verify(set(row)==set(expected), (label, set(row)^set(expected)))
    for field, correct in expected.items():
        equal(label+'.'+field,row[field],correct)


def check_path(summary, journal, months, open_rows, days):
    start, name, cost, mode = current
    fee, rate, haircut = SCHEDULE[cost]
    b, s = (1+haircut)*(1+rate), (1-haircut)*(1-rate)
    q, basis = defaultdict(D), defaultdict(D)
    cash, due, distributions, realized = BASE, ZERO, ZERO, ZERO
    account, wealth, active, deficit, short = [], [], [], [], []
    floormark = 2*BASE if mode == 'delayed' else BASE
    payouts_exceed = []
    for m in months:
        month = m['month']
        clock = days[month]
        first, fourth = clock[0][0], clock[3][0]
        sold = any(x['side']=='sell' for x in journal.get(first,[]))
        for day, marks in clock:
            if day == fourth:
                cash += due
                due = ZERO
            orders = journal.pop(day, [])
            verify(len(set(x['symbol'] for x in orders)) == len(orders), 'split order')
            for x in orders:
                sym, v = x['symbol'], D(x['marked'])
                sale = x['side']=='sell'
                verify(v>0 and x['side'] in {'sell','buy'} and
                       day==(first if sale or not sold else fourth), ('order clock', x))
                equal('settled', x['settled'], fourth if sale else day)
                equal('slippage', x['slippage'], v*haircut)
                equal('fee', x['fee'], fee + rate*v*(1-haircut if sale else 1+haircut))
                flow = s*v-fee if sale else -b*v-fee
                equal('cash_flow', x['cash_flow'], flow)
                retired = profit = ZERO
                complete = False
                if sale:
                    value = q[sym]*marks[sym]
                    verify(v < value + D('1e-6') and value > 0, 'negative position')
                    complete = abs(value-v)<D('1e-6')
                    verify(v>=25 or complete, 'undersized partial sale')
                    retired = basis[sym] if complete else basis[sym]*v/value
                    profit = flow-retired
                    realized += profit
                    due += flow
                    if complete:
                        del q[sym],basis[sym]
                    else:
                        q[sym] -= v/marks[sym]
                        basis[sym] -= retired
                else:
                    q[sym] += v/marks[sym]
                    basis[sym] -= flow
                    cash += flow
                equal('retired', x['retired'], retired)
                equal('profit', x['profit'], profit)
                equal('closure', x['closure'], int(complete))
            if day == m['pay_date']:
                verify(day==fourth and due==0, 'payment timing')
                distributions += D(m['paid'])
                cash -= D(m['paid'])
            verify(cash >= D('-1e-6'), 'overdraft')
            net = cash + due + sum((units*marks[t]*s-fee for t,units in q.items()),ZERO)
            account.append((day, net))
            wealth.append((day, net+distributions))
            if m['eligible']=='1':
                active.append((day, net))
                if net < floormark-D('1e-6'):
                    deficit.append(day)
            if net < BASE-D('1e-6'):
                short.append(day)
        equal('cash',m['cash'],cash)
        equal('closing',m['closing'],net)
        equal('profit_to_date',m['realized'],realized)
        payouts_exceed.append(max(ZERO, distributions-max(ZERO,realized)))
    verify(not journal, 'off calendar transaction')
    verify(set(open_rows)==set(q), 'open lots')
    for sym, row in open_rows.items():
        market = q[sym]*marks[sym]
        equal('open.market', row['market'], market)
        equal('open.basis', row['basis'], basis[sym])
        equal('open.estimated_exit', row['estimated_exit'], market*s-fee)
        equal('open.open_gain', row['open_gain'], market*s-fee-basis[sym])
    enabled = [m for m in months if m['eligible']=='1']
    parts = {'initial_year':months[:12], 'trailing_year':months[-12:], 'all_months':months,
             'after_2020':[m for m in months if m['month']>'2020-12'], 'active':enabled}
    for label, rows in parts.items():
        check_group(label, summary[label], segment(rows))
    check_group('account',summary['account'],drawdown(account,BASE,'start'))
    check_group('wealth',summary['wealth'],drawdown(wealth,BASE,'start'))
    check_group('active_decline',summary['active_decline'],
                drawdown(active,D(enabled[0]['opening']) if enabled else BASE,summary['trigger'] or 'start'))
    first = next((r['pay_date'] for r in months if D(r['paid'])>0),'')
    full = next((r['pay_date'] for r in months if D(r['paid'])==MONTHLY),'')
    trigger = next((days[m['month']][-1][0] for m in months if D(m['closing'])>=BASE*4),'') if mode=='delayed' else ''
    hi = max(months,key=lambda x:D(x['gain']))
    lo = min(months,key=lambda x:D(x['gain']))
    fields = dict(first_payment=first,first_full=full,trigger=trigger,days=len(account),
        first_eligible=enabled[0]['month'] if enabled else '',
        first_short=next((m['month'] for m in enabled if D(m['paid'])<MONTHLY),''),
        active_low=min((v for _,v in active),default=None), first_breach=deficit[0] if deficit else '',
        under_initial_days=len(short),days_below_threshold=len(deficit),
        end_payout_above_positive_realized=payouts_exceed[-1],
        max_payout_above_positive_realized=max(payouts_exceed),
        high_month=hi['month'],low_month=lo['month'],best=D(hi['gain']),loss=D(lo['gain']),
        no_best_month_arithmetic=net+distributions-BASE-max(ZERO,D(hi['gain'])),
        balance_below_initial_at_end=max(ZERO,BASE-net))
    for k,x in fields.items():
        equal(k,summary[k],x)
    for k,x in summary['charged'].items():
        equal('charged.'+k,x,sum(D(r[k]) for r in months))
    for k,x in summary['end'].items():
        equal('end.'+k,x,D(months[-1][k]))


if __name__=='__main__':
    before=json.loads((HERE/'IndependentBefore.json').read_text())
    receipt=json.loads((HERE/'Receipt.json').read_text())
    verify(before['code']==receipt['code_sha256']==digest(HERE/'reconcile.py') and
           before['independent_months']==receipt['independent_values_sha256'],'prior record')
    files=json.loads((ROOT/'Receipt.json').read_text())['files']
    verify(files['Months.csv']==receipt['primary_sha256'],'ledger version')
    for file, hashed in files.items():
        verify(digest(ROOT/file)==hashed,'output changed')
    days,_=history()
    journals,positions,paths=defaultdict(lambda:defaultdict(list)),defaultdict(dict),defaultdict(list)
    for row in records(ROOT/'Months.csv'):
        paths[key(row)].append(row)
    for row in records(ROOT/'Orders.csv'):
        journals[key(row)][row['date']].append(row)
    for row in records(ROOT/'Open.csv'):
        verify(row['symbol'] not in positions[key(row)],'duplicate open lot')
        positions[key(row)][row['symbol']]=row
    for row in json.loads((ROOT/'Summary.json').read_text()):
        current=key(row)
        check_path(row,journals.pop(current,{}),paths.pop(current),positions.pop(current,{}),days)
    verify(not any((paths,journals,positions)), 'account missing')
    print(len(errors), 'differences', len(checks), 'fields', sum(checks.values()), 'items')
    for e in errors[:15]:
        print(e)
    verify(not errors, 'journal errors')
    write(HERE/'Journal.json',encode(dict(checks=checks,maxima=worst,hashes=files,
        checker=digest(Path(__file__)), differences=len(errors), independent_digest_verified=True)))
