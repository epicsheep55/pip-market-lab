"""Independent audit of saved monthly valuations. Run Python 3.12 -B -I -S."""
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / 'pulse33'
PINS = {
    'ideas/critic/Check.json': 'b205cfd98b6709edf50c44d517828c8541013b929464d47eff94010415a0e403',
    'ideas/Result.json': 'a4b2cfc48ad924207c478e8a4d752f185b3ee3d5d8164fa794457ae119f9c5c1',
    'robustness/Months.csv': '6a2fe5361a1a1ef39f95a0e78471e09fe68c2f4ff43ad5a6295eaef556624d71',
    'robustness/Result.json': 'db370e3aca09244930ee95b479200c672df440eedc2bd28b6eefbe80e0a180af',
}
PLANS = {
    'stock.full': (2016, 126), 'stock.early': (2016, 60), 'stock.late': (2021, 66),
    'crypto.Long': (2020, 83), 'crypto.Late': (2024, 35)
}
INITIAL = D(40000)
GOAL = D(4000)


def require(cond, problem):
    if not cond:
        raise ValueError(problem)


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def read(name):
    file = SOURCE / name
    require(digest(file) == PINS[name], name + ' changed')
    data = file.read_text(encoding='utf-8-sig')
    if name.endswith('.csv'):
        return list(csv.DictReader(io.StringIO(data)))
    return json.loads(data, parse_float=D)


def fmt(value):
    return str(value.quantize(D('0.01'), rounding=ROUND_HALF_UP))


def close(actual, expected, name, tol=D('0.005')):
    require(abs(D(actual)-D(expected)) <= tol, f'{name} disagrees: {actual} versus {expected}')


def dates(group):
    year, n = PLANS[group]
    return [f'{year+i//12}-{i%12+1:02}' for i in range(n)]


def validate(key, rows, terminal):
    group = key.rsplit('.', 2)[0]
    require([x[0] for x in rows] == dates(group), key + ' wrong calendar')
    path = [INITIAL] + [D(x[1]) for x in rows]
    require(all(x.is_finite() and x >= 0 for x in path), key + ' missing or invalid price')
    close(path[-1], terminal, key + ' terminal')
    return path


def sources():
    stock = read('ideas/Result.json')['accounts']['40000']
    crypto = read('robustness/Result.json')['cases']
    index = defaultdict(list)
    for m in read('robustness/Months.csv'):
        if D(m['budget_usd']) == INITIAL:
            index[(m['span'],m['cost'],m['strategy'])].append(m)
    paths, blocked = {}, {}
    for a in read('ideas/critic/Check.json')['cases']:
        if a['capital'] != INITIAL:
            continue
        period, cost, rule = a['period'], a['cost'], a['rule']
        key = '.'.join(['stock',period,cost,rule])
        require(key not in paths, key + ' duplicate')
        public = stock[cost if period == 'full' else cost+'_'+period][rule]
        rows = [(m['month'],m['closing']) for m in a['monthly']]
        path = validate(key, rows, public['cash'])
        close(path[12]-INITIAL, public['first_12_net'], key+' first 12')
        close(D(a['drawdown'])*100, public['drawdown_pct'], key+' published daily drawdown')
        require(len(rows)==public['months'], key+' month count')
        paths[key] = (path, D(public['drawdown_pct']), public['losing_months'],
                      public['months_at_least_4000'], public['worst_month_net'])
    for a in crypto:
        if D(a['budget_usd']) != INITIAL:
            continue
        identity = (a['span'], a['cost'], a['strategy'])
        key = '.'.join(('crypto',) + identity)
        require(key not in paths and key not in blocked, key+' duplicate')
        if a['status']=='withheld':
            require(identity not in index and a['end_usd'] is None and a['drawdown_pct'] is None
                    and a['completed_months']==5 and a['open_positions']==3, key+' unresolved')
            blocked[key] = {k:a[k] for k in ('completed_months','blocked_exit','blocked_asset',
                                              'blocked_reason','open_positions','end_usd','drawdown_pct')}
            continue
        require(a['status'] in {'settled','cash_only'} and a['open_positions']==0,key+' open')
        series = index.pop(identity)
        rows = [(m['month'],m['liquidation_usd']) for m in series]
        path = validate(key, rows, a['end_usd'])
        require(len(rows)==a['completed_months']==a['months'],key+' month count')
        for m,before,after in zip(series,path,path[1:]):
            close(after-before,m['change_usd'],key+' month delta',D('0.0000001'))
            if int(m['open_positions']) == 0:
                close(after,m['cash_usd'],key+' settled cash',D('0.0000001'))
        close(path[12]-INITIAL, a['first12_net_usd'], key+' first 12')
        close((path[-1]-path[12])/(len(path)-13), a['later_monthly_net_usd'], key+' later')
        paths[key] = (path,D(a['drawdown_pct']),a['loss_months'],a['reached_4000_months'],a['worst_month_usd'])
    planned = {f'stock.{p}.{c}.{r}' for p,c in [('full','standard'),('full','stress'),
                 ('early','standard'),('late','standard')] for r in ['cash','equal','spy','strategy']}
    planned |= {f'crypto.{p}.{c}.{r}' for p in ['Long','Late'] for c in ['Base','Stress']
                for r in ['Cash','Quiet','Loud','Fixed','Hold']}
    require(not index and set(paths)|set(blocked)==planned and
            set(blocked)=={'crypto.Long.Base.Quiet','crypto.Long.Stress.Quiet'},'coverage mismatch')
    return paths,blocked


def declines(path, calendar):
    # Compare each month-end with every earlier balance, including the initial cash.
    dd, peak, trough = max(((a-b)/a*100,i,j) for i,a in enumerate(path) if a>0
                           for j,b in enumerate(path) if j>=i)
    labels = ['initial'] + calendar
    return {'percent':fmt(dd),'peak':labels[peak] if dd else None,'trough':labels[trough] if dd else None,
            'peak_value':fmt(path[peak]) if dd else None,'trough_value':fmt(path[trough]) if dd else None}


def check_failures():
    key = 'crypto.Late.Base.Cash'
    rows = [(m,INITIAL) for m in dates('crypto.Late')]
    for defect in [rows[:-1],rows[:1]+rows,rows[::-1],[(rows[0][0],D('NaN'))]+rows[1:],
                   rows[:-1]+[(rows[-1][0],D(8))]]:
        try:
            validate(key,defect,INITIAL)
        except ValueError:
            continue
        raise ValueError('bad series accepted')
    require(declines([INITIAL,D(20000),INITIAL],['a','b'])['percent']=='50.00','initial high missed')


def audit():
    require(sys.version_info[:2]==(3,12),'Python 3.12 required')
    check_failures()
    paths, blocked = sources()
    cases, months, window_hits, windows = {},Counter(),Counter(),Counter()
    for key,(path,daily,losses,hit,worst) in sorted(paths.items()):
        group = key.rsplit('.',2)[0]
        calendar = dates(group)
        months.update(calendar)
        n = len(calendar)
        delta = [b-a for a,b in zip(path,path[1:])]
        require(sum(x<0 for x in delta)==losses and sum(x>=GOAL for x in delta)==hit,key+' month counts')
        close(min(delta),worst,key+' worst')
        decline = declines(path,calendar)
        require(D(decline['percent'])<=daily+D('0.005'),key+' daily lower than month-end')
        later = (path[-1]-path[12])/(n-12)
        mean = (path[-1]-INITIAL)/n
        twelve = [(v-u,i) for i,(u,v) in enumerate(zip(path,path[12:]))]
        for gain,i in twelve:
            pair = (calendar[i],calendar[i+11])
            windows[pair] += 1
            if gain>=12*GOAL:
                window_hits[pair] += 1
        best,j = max(twelve)
        cases[key] = {
            'months':n,'first':calendar[0],'last':calendar[-1],'m12':fmt(path[12]),'m16':fmt(path[16]),
            'later_mean':fmt(later),'overall_mean':fmt(mean),'end':fmt(path[-1]),
            'passed':{'m12':path[12]>=88000,'m16':path[16]>=104000,'later_mean':later>=GOAL,
                      'overall_mean':mean>=GOAL,'both_endpoints':path[12]>=88000 and path[16]>=104000},
            'losing_months':losses,'months_up_4000':hit,'worst_month':calendar[delta.index(min(delta))] if losses else None,
            'worst_change':fmt(min(delta)),'month_end_drawdown':decline,'published_daily_drawdown_pct':fmt(daily),
            'posthoc_windows_up_48000':sum(gain>=12*GOAL for gain,_ in twelve),
            'best_posthoc_window':{'from':calendar[j],'to':calendar[j+11],'opening':fmt(path[j]),'gain':fmt(best)}}
    sets = {'all':list(cases),'investments':[k for k in cases if not k.lower().endswith('.cash')],
            'idle':[k for k in cases if k.lower().endswith('.cash')]}
    counts = {label:{'cases':len(keys),**{test:sum(cases[k]['passed'][test] for k in keys)
               for test in ['m12','m16','both_endpoints','later_mean','overall_mean']}} for label,keys in sets.items()}
    return {
        'design_sha256':digest(HERE/'Design.md'),'script_sha256':digest(Path(__file__)),
        'inputs_sha256':PINS,'python':sys.version.split()[0],
        'planned':len(paths)+len(blocked),'blocked':blocked,'qualifying_counts':counts,
        'month_rows':months.total(),'distinct_calendar_months':len(months),
        'months_with_most_variants':max(months.values()),'twelve_month_windows':windows.total(),
        'distinct_windows':len(windows),'windows_up_48000':window_hits.total(),
        'distinct_windows_with_any_hit':len(window_hits),
        'paths_with_any_window_up_48000':sum(c['posthoc_windows_up_48000']>0 for c in cases.values()),
        'highest_terminal_case':max(cases,key=lambda k:D(cases[k]['end'])),
        'cases':cases,'negative_tests':'missing, duplicate, reversed, invalid, wrong terminal rejected. Initial peak included.'}


if __name__=='__main__':
    print(json.dumps(audit(),sort_keys=True,indent=2))
