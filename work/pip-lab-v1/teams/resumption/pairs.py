"""Post-score arithmetic comparison only. This reader tests no new rule."""
from collections import Counter
import csv
from datetime import datetime,UTC
import json
from lock import HERE,need,sha,verify


def read(name):
    with (HERE/name).open(encoding='ascii',newline='') as f:
        for row in csv.DictReader(f):
            if (row['window']=='full' and row['rule']=='renew' and row['scenario']=='standard'
                    and not row['omitted'] and row['mode'] in ('base','timer')):
                yield row


def when(t):
    return datetime.fromtimestamp(int(t),UTC).strftime('%Y-%m-%d %H:%M')


def main():
    proof=json.loads((HERE/'Receipt.json').read_bytes())['sealed']['files']
    for name in proof:
        need(sha(HERE/name)==proof[name]['sha256'],name)
    events=list(read('events.csv'))
    gaps=list(read('gaps.csv'))
    results={r['group']+r['mode']:r for r in read('cases.csv')}
    summary={}
    for cohort in ('earlier','legacy'):
        original,diagnostic=([r for r in events if r['group']==cohort and r['mode']==mode]
                             for mode in ('base','timer'))
        waiting={r['entry']:r for r in gaps if r['group']==cohort and r['mode']=='base'}
        pairs=[]
        for base,other in zip(original,diagnostic,strict=True):
            need(all(base[k]==other[k] for k in ('entry','decision','symbol','stake','paid','extensions')),
                 'unequal position')
            if base['reason']!='forced':
                need(all(base[k]==other[k] for k in ('exit','reason','net')),'non-interrupted difference')
                continue
            gap=waiting[base['entry']]
            need(gap['eligible']==base['exit'] and int(gap['eligible'])==int(gap['resumed'])+7200,
                 'eligibility')
            need(other['reason'] in ('post_time','post_stop'),'unexpected post-gap sale')
            pairs.append(dict(symbol=base['symbol'],entry=when(base['entry']),missing=when(gap['first_gap']),
                              first_bucket=when(gap['first_return']),original_due=when(gap['scheduled']),
                              forced_sale=when(base['exit']),diagnostic_sale=when(other['exit']),
                              diagnostic_type=other['reason'],base_net=int(base['net']),
                              diagnostic_net=int(other['net']),change=int(base['net'])-int(other['net'])))
        total=sum(p['change'] for p in pairs)
        require_change=int(results[cohort+'base']['net'])-int(results[cohort+'timer']['net'])
        need(len(pairs)==len(waiting) and total==require_change,'difference missing')
        largest=max(p['change'] for p in pairs)
        summary[cohort]=dict(paired_positions=len(original),interrupted=len(pairs),
                             improved=sum(p['change']>0 for p in pairs),
                             worse=sum(p['change']<0 for p in pairs),
                             ties=sum(p['change']==0 for p in pairs),advantage=total,
                             excluding_largest_advantage=total-largest,pairs=pairs)
    stats=Counter()
    with (HERE/'events.csv').open(encoding='ascii',newline='') as f:
        for row in csv.DictReader(f):
            stats[row['reason']]+=1
            need((row['reason']=='writeoff')==(row['sale_at']==row['ratio']==''),'sale label')
    summary.update(stage='post-score paired arithmetic only',events=dict(stats),source=sha(HERE/'Receipt.json'),
                   code=sha(HERE/'pairs.py'))
    print(verify('Pairs.json',summary,create=True))


if __name__=='__main__':
    main()
