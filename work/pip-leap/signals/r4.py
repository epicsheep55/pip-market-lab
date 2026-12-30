"""R4. Pair by the information available before marks. One fixed delayed endpoint."""
from collections import defaultdict, Counter
from itertools import combinations
from pathlib import Path
import hashlib,json
from statistics import mean

if not __debug__: raise ValueError('Enable assertions')
p=Path(__file__).resolve().parent
b=(p.parents[2]/'work/pip-market-qa/check-c2.json').read_bytes()
assert hashlib.sha256(b).hexdigest()=='9480fcd304a24fc6ee41468462ddc38bd0a0b4bac14e1f64c726b2be7ff78398'
d=json.loads(b)
events=d['events']

def plan(rows):
    starts=defaultdict(list)
    for i,(at,team,sym,score) in enumerate(rows):
        starts[at].append((i,team,sym,score))
    same_score=[];high=[];same_team=[];same_symbol=[];no_vote=[]
    for stamp,group in sorted(starts.items()):
        for (i,a,x,s),(j,b,y,t) in combinations(group,2):
            if a==b: same_team.append((i,j))
            if x==y: same_symbol.append((i,j))
            if (s>=10)!=(t>=10): no_vote.append((i,j))
            if (s>=11)!=(t>=11): high.append((i,j) if s>t else (j,i))
            if (a=='majors')!=(b=='majors') and s==t:
                same_score.append((j,i) if a=='majors' else (i,j))
    return dict(starts=len(starts),sizes=dict(Counter(len(s) for s in starts.values())),
                same_team=same_team,same_symbol=same_symbol,below10=no_vote,high=high,same_score=same_score)

assign=plan([(e['at'],e['team'],e['symbol'],e['yes']) for e in events])
assert not any(assign[k] for k in ('same_symbol','same_team','below10'))
assert len(assign['high'])==6 and len(assign['same_score'])==2
assert len({(e['symbol'],e['at']) for e in events})==len(events)
def result(pairs,records):
    # Reject incomplete matched outcomes as a whole. Never substitute an easier control.
    deltas=[];offsets=[]
    for i,j in pairs:
        x,y=records[i],records[j]
        if x['state']!='measured' or y['state']!='measured': return None
        assert x['at']==y['at']
        assert all(900<=e['mark']-e['at']<=1080 for e in (x,y))
        deltas.append(100*.998*(x['bid']/x['ask']-y['bid']/y['ask']))
        offsets.append(abs(x['mark']-y['mark']))
    return dict(n=len(pairs),mean_pp=mean(deltas),mark_offsets_s=offsets) if pairs else None
assert result(assign['same_team'],events) is None
invalid=list(events)
i=assign['same_score'][0][0]
invalid[i]=dict(events[i],state='waiting')
assert result(assign['same_score'],invalid) is None
print('Eligible plans before any outcome lookup',assign)
for family in ('high','same_score'):
    stats=result(assign[family],events)
    assert len(set(stats['mark_offsets_s']))==stats['n'] and min(stats['mark_offsets_s'])>0
    print(family,stats)
print('Distinct events with two delayed marks for one entry: 0.')
