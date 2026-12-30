"""Independent finite-set replication of the report's timing and outlier claims."""
import json
from decimal import Decimal as D
from itertools import combinations
from pathlib import Path

if not __debug__: raise ValueError('Enable assertions')
here=Path(__file__).resolve().parent
doc=json.loads((here/'signals.json').read_bytes())
snap=json.loads((here.parents[2]/'work/pip-market-qa/check-c2.json').read_bytes(),parse_float=D)
events=[r for r in snap['events'] if r['state']=='measured']
def ret(r):
    return r['bid']*D('.998')/r['ask']-1
def disjoint(a,b):
    return min(a['mark'],b['mark']) <= max(a['at'],b['at'])
def distinct(rows):
    return all(disjoint(a,b) for a,b in combinations(rows,2))
def total(rows):
    return sum(map(ret,rows))

assert len(events)==20 and all(abs(100*ret(r)-r['change'])<D('1e-11') for r in events)
best=max(events,key=ret)
assert best['symbol']=='TAOUSDT'
majors=[e for e in events if e['team']=='majors']
other=[e for e in events if e['team']!='majors']
assert len(majors)==4 and distinct(majors)
assert all(any(not disjoint(a,b) for b in majors) for a in other)
extra=[a for a in other if a['at'] not in {m['at'] for m in majors}]
assert len(extra)==8 and all(ret(r)<0 for r in extra)
for k,size,count in [(10,4,315),(11,4,18),(12,3,2)]:
    obs=[e for e in events if e['yes']>=k]
    combos=[group for group in combinations(obs,size) if distinct(group)]
    assert not any(distinct(group) for group in combinations(obs,size+1))
    assert len(combos)==count==doc['check_c2']['timing'][str(k)]['number_of_max_sets']
    assert all((total(group)>0)==(best in group) for group in combos)
    wins=sum(total(group)>0 for group in combos)
    assert wins==doc['check_c2']['timing'][str(k)]['positive_max_sets']
    print(f'>={k} YES, {wins}/{count} max-size sets positive. Positive iff largest TAO move included.')
for name in sorted({e['symbol'] for e in events}):
    kept=[e for e in events if e['symbol']!=name]
    subset=[e for e in kept if e['yes']>=11]
    assert (total(subset)/len(subset) < total(kept)/len(kept))==(name=='TAOUSDT')
roster=json.loads((here/'roster.json').read_bytes())
assert len({r['name'] for r in roster})==len(roster)==15
assert all(set(r)=={'name','task1','task2','outcome1','outcome2'} and all(r.values()) for r in roster)
print('Confirmed disjoint-set bounds, all 10 symbol omissions and 15 two-pass records.')
