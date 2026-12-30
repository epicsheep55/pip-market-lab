"""Post-audit explanation of overlapping entries, using only the original Keep schedules."""
import json
import sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs import BASE, HERE, load, need, rows, sha

need(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'Python 3.12 -B')
receipt = json.loads((HERE/'Receipt.json').read_bytes())
need(receipt['source']['pins']['Computed.json']==sha(BASE/'Computed.json'),'output pin')
for name, target in load('Computed.json').items():
    need(sha(BASE/name)==target, name)


def select(name,cost,window='later'):
    return [r for r in rows(name+'.csv') if (r['mode'],r['excluded'],r['cost'],r['window'])
            == ('Keep','',cost,window)]


overlap = Counter()
evidence = []
t = select('Sales','standard')
starts = {(r['entry'],r['ticker']):r for r in t}
cut = select('Declined','stress')
weekly = {r['date']:r for r in select('Decisions','standard')}
for r in cut:
    d,s = r['date'],r['ticker']
    z = weekly[d]
    symbols = z['open_after'].split()
    need(s in z['top3'].split() and int(z['positive'])>=6, 'ranking disagreement')
    if (d,s) in starts:
        status = 'bought'
    elif s in symbols:
        status = 'already held'
        need(any(x['ticker']==s and x['entry']<d<=x['exit'] for x in t),'carried ticker')
    elif any(x['ticker']==s and x['exit']==d and x['reason'] in ('gap','rank') for x in t):
        status = 'sold at open'
    else:
        need(len(symbols)==3,'empty place')
        status = 'no place'
    overlap[status]+=1
    if d==cut[0]['date']:
        witness = starts.get((d,s))
        evidence.append(dict(ticker=s,standard=status,
                             exit=witness['exit'] if witness else None,
                             net=int(witness['net']) if witness else None))
need(overlap['bought']==sum(x['entry']>=cut[0]['date'] for x in t),'later buys')
scope = {}
for window in ('early','later'):
    for cost in ('standard','stress'):
        batches = Counter()
        for lot in select('Sales',cost,window):
            batches[lot['entry']]+=int(lot['net'])
        date, gain = max(batches.items(),key=lambda x:x[1])
        need(sum(batches.values())==receipt[window][cost]['Keep']['net'],'group totals')
        scope[window+'_'+cost] = dict(positive_batches=sum(g>0 for g in batches.values()),
                                       total_batches=len(batches),best_date=date,best_total=gain,
                                       net_less_best_batch=sum(batches.values())-gain)
out = dict(exploratory='Source schedules only. No reranking or repricing.',checker=sha(HERE/'groups.py'),
           parent=sha(HERE/'Receipt.json'),standard_outcome_of_stress_denials=dict(overlap),
           first_refusal_date=cut[0]['date'],first_batch=evidence,buy_date_groups=scope)
target = HERE/'Groups.json'
blob = (json.dumps(out,sort_keys=True,indent=2)+'\n').encode()
if not target.exists():
    with target.open('xb') as f:
        f.write(blob)
need(blob==target.read_bytes(),'diagnostic changed')
print(blob.decode())
