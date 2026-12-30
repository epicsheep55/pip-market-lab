"""Cohort and exact matched-control summaries. Integer gains are in 1e-5 quote micros."""
from collections import Counter,defaultdict
from fractions import Fraction as F
from cost_math import UNIT,MODES,EXTRA

def label(r):
    return r['symbol'],r['block']//9

def get(r,m,d):
    return 0 if d is None else r['gains'][m][d]

def controls(rows,m):
    groups=defaultdict(list)
    for r in rows:
        groups[label(r)].append(r)
    any_order=F(0)
    active_only=F(0)
    for grp in groups.values():
        live=[q for q in grp if q['day'] is not None]
        any_order+=F(sum(get(q,m,p['day'])for q in grp for p in live),len(grp))
        if live:
            active_only+=F(sum(get(q,m,p['day'])for q in live for p in live),len(live))
    return {'cash':0,'immediate':sum(get(r,m,0)for r in rows),
            'permuted':any_order,'active_permuted':active_only}

def contrast(rows,m):
    if not rows:
        return {}
    total=sum(get(r,m,r['day'])for r in rows)
    return {k:F(total-y,len(rows)*UNIT)for k,y in controls(rows,m).items()}

def passes(delta):
    return bool(delta) and min(delta.values())>0

def describe(rows,m):
    fired=[r for r in rows if r['day'] is not None]
    gain=[get(r,m,r['day'])for r in fired]
    diff=contrast(rows,m)
    mode='primary' if m in EXTRA else m
    kinds=Counter(r['sales'][mode][r['day']][1]for r in fired)
    return dict(n=len(rows),triggered=len(gain),wins=sum(y>0 for y in gain),
        exits=dict(kinds),entry_above=sum(not r['still_below'] for r in fired),
        paid_sum=F(sum(gain),UNIT),delta_mean=diff,
        comparator_mean={k:F(v,len(rows)*UNIT)for k,v in controls(rows,m).items()}if rows else {},
        pass_test=passes(diff))

def score(allrows,names):
    rows=[r for r in allrows if r.get('gains')]
    def table(group):
        return {m:describe(group,m)for m in MODES+EXTRA}
    whole=table(rows)
    halves=[table([r for r in rows if r['block']//9==h])for h in range(2)]
    namescores={a:describe([r for r in rows if r['symbol']==a],'primary')for a in names}
    def omit(key):
        ids=sorted(set(key(r)for r in rows if key(r) is not None))
        return {x:contrast([r for r in rows if key(r)!=x],'primary')for x in ids}
    sensitivity={'name':omit(lambda r:r['symbol']),
        'block':omit(lambda r:str(r['block'])),
        'trigger':omit(lambda r:f"{r['symbol']}.{r['block']}" if r['day'] is not None else None)}
    conditions={'support':len(rows)==108,'primary':whole['primary']['pass_test'],
        'halves':all(h['primary']['pass_test']for h in halves),
        'stress':whole['stress']['pass_test'],'forward':whole['forward']['pass_test']}
    for k,tests in sensitivity.items():
        conditions['omit_'+k]=bool(tests) and all(passes(d)for d in tests.values())
    return dict(whole=whole,halves=halves,by_symbol=namescores,
        exclusions=[r for r in allrows if not r.get('gains')],sensitivity=sensitivity,
        gates=conditions,pass_test=all(conditions.values()))
