"""Compare independent model results to the lead files only after both are scored."""
from pathlib import Path
import csv, gzip, json, math
from collections import Counter
from statistics import median
from replicate import HERE, UP, FULL, GROWTH, data, digest, check, PLAN

def lead(name):
    with (UP/(name+'.csv')).open('r',encoding='utf-8-sig',newline='') as stream:
        return list(csv.DictReader(stream))

def key(row):
    return tuple(row[k] for k in ('strategy','cost','mode','month','start','symbol') if k in row)

def verify(name, independent):
    table = {key(row): row for row in independent}
    check(len(table) == len(independent), 'duplicate reference key')
    actual = lead(name)
    worst = Counter()
    numeric = 0
    for row in actual:
        ref = table.pop(key(row))
        for field, v in row.items():
            expected = ref[{'peak_day':'peak','trough_day':'trough'}.get(field,field)]
            if isinstance(expected,str):
                check(expected == v, (name, key(row), field, expected, v))
            else:
                numeric += 1
                gap = abs(expected-float(v))
                lim = 0 if isinstance(expected,int) else (1e-11 if field in {'drawdown','weight'} else 1e-6)
                check(gap <= lim, (name, key(row), field, expected,v))
                worst[field] = max(worst[field],gap)
    check(not table, (name, 'missing records', len(table)))
    return {'rows':len(actual),'numeric':numeric,'max_error':dict(worst)}

def signals():
    archive, _ = data(set(FULL)|{'QQQ','SPY'})
    daily = list(archive)
    history = [d for i,d in enumerate(daily) if '2016-01' <= d < '2026-07' and daily[i-1][:7] != d[:7]]
    checks = Counter()
    for first, row in zip(history,lead('Signals'),strict=True):
        k = daily.index(first)
        check((first, first[:7], daily[k-1],daily[k-127]) == (row['first'],row['month'],row['through'],row['from_date']), 'date mismatch')
        def index(d):
            return math.fsum(w * archive[d][s] / archive[daily[k-127]][s] for s,w in GROWTH.items())
        drop = 1 - index(daily[k-1])/max(index(d) for d in daily[k-127:k])
        rise = archive[daily[k-1]]['IEF'] > archive[daily[k-64]]['IEF']
        st = 'normal' if drop < .10 else ('bonds' if rise else 'cash')
        check(abs(drop-float(row['drop'])) < 1e-12 and int(row['bond_up']) == int(rise) and st == row['state'], 'signal mismatch')
        checks[st] += 1
    return dict(checks)

def attribution(accounts):
    tally = {}
    parts = lead('Attribution')
    for row in parts:
        k = tuple(row[f] for f in ('strategy','cost','mode'))
        agg = tally.setdefault(k,Counter())
        check(abs(float(row['proceeds']) - float(row['paid_in']) - float(row['contribution'])) < 1e-6, 'contribution')
        for field in ('buys','sales','fees','contribution'):
            agg[field] += float(row[field])
    for record in accounts:
        group = tuple(record[f] for f in ('strategy','cost','mode'))
        agg = tally.pop(group, Counter())
        for field in ('buys','sales','fees','contribution'):
            check(abs(agg[field]-record['net' if field=='contribution' else field]) < 1e-6, (group,field))
    check(not tally, 'unknown group')
    return len(parts)

def challenge(tables):
    starts = {key(row): row for row in tables['Starts']}
    both = {}
    for fee in ('standard','stress'):
        for window in ('all','january'):
            own = {k[3]:v for k,v in starts.items() if k[:3]==('adaptive',fee,'retain') and (window=='all' or k[3].endswith('-01'))}
            pairs = [(v, starts['fixed',fee,'retain',m]) for m,v in own.items()]
            better = lambda a,b:a['cash'] > b['cash'] + .000001
            smaller = lambda a,b:a['drawdown'] < b['drawdown'] - .000000001
            both[fee+'_'+window] = dict(starts=len(own), more=sum(better(a,b) for a,b in pairs),
                less=sum(better(b,a) for a,b in pairs), smaller=sum(smaller(a,b) for a,b in pairs),
                both=sum(smaller(a,b) and better(a,b) for a,b in pairs),
                winning_starts=[a['start'] for a,b in pairs if better(a,b)],
                median_net_gap=median(a['net']-b['net'] for a,b in pairs))
    return both

def main():
    book = HERE/'Model.json.gz'
    summary = json.loads((HERE/'Independent.json').read_text())
    check(summary['plan'] == PLAN == digest(UP/'Plan.md') and summary['model']==digest(book)
          and summary['program']==digest(HERE/'replicate.py'), 'reference modified')
    tables = json.loads(gzip.decompress(book.read_bytes()))
    result = {'independent':digest(HERE/'Independent.json'), 'checker':digest(Path(__file__)),
              'files':{s:digest(UP/(s+'.csv')) for s in list(tables)+['Signals','Attribution']},
              'records':{name:verify(name,rows) for name,rows in tables.items()},
              'signals':signals(), 'attribution_rows_reconciled_to_net':attribution(tables['Accounts']),
              'paired':challenge(tables)}
    (HERE/'Match.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(result['paired'])

if __name__=='__main__':
    main()
