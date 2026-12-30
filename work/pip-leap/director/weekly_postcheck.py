"""Descriptive post-result audit, with no change to the locked weekly calculation."""
from collections import defaultdict
from itertools import combinations,product
from fractions import Fraction as Q
from hashlib import sha256
from math import prod
from pathlib import Path
import json
D=Path(__file__).resolve().parent
SOURCE='c1a578f3d7835fcbffc02387fbdb86788fb888b5a5c5dcf9e7901693a8e07a75'
P=723662
PP=Q(100,P)

def exact(rows,stat,block):
    # Other starts contribute the same under every allowed mask.
    groups=defaultdict(list)
    actual=0
    for row in rows:
        a,b=row['repeat']
        if a==b:continue
        key=tuple(row['leaders'])+(row['i']>=40 if block=='pair_half' else None,)
        x,y=row['gains']['primary']
        groups[key].append((int(a),y-x))
        if a:actual+=y-x
    sets=[]
    for group in groups.values():
        count=sum(x[0]for x in group)
        assert len(group)<22
        sets.append([sum(v)for v in combinations([r for f,r in group],count)])
    ways=prod(map(len,sets))
    assert ways==stat['schedules']<=500000
    total=squares=above=ties=0
    for c in product(*sets):
        score=sum(c)
        total+=score
        squares+=score**2
        above+=score>actual
        ties+=score==actual
    e=Q(total,ways)
    v=Q(squares,ways)-e*e
    assert (actual-e)/(2*len(rows))==Q(stat['residual'])
    assert v/(4*len(rows)**2)==Q(stat['variance'])
    return dict(total=ways,higher=above,ties=ties,at_least=above+ties,
                inclusion_share=Q(above+ties,ways),residual_pp=PP*Q(stat['residual']))

def diagnose(panel):
    complete=[r for r in panel['rows']if r['status']=='priced']
    actual=panel['controls']['primary']
    n=len(complete)
    orig=Q(actual['mean_original'])
    skip=Q(actual['mean_skipping'])
    effect=Q(actual['effect'])
    null=Q(actual['expected'])
    assert orig+effect==skip
    fixed=actual['repeats']*Q(6129,2*n)
    totals=defaultdict(int)
    skipped=defaultdict(int)
    friction=0
    for r in complete:
        for a,i,x,y in zip(r['leaders'],r['repeat'],r['gains']['raw'],r['gains']['primary']):
            totals[a]+=y
            if i:
                skipped[a]+=y
                friction+=x-y-6129
    assert sum(totals.values())==2*n*orig
    assert sum(skipped.values())==-2*n*effect
    raw=Q(panel['controls']['raw']['effect'])
    spread=Q(friction,2*n)
    assert raw+fixed+spread==effect
    omissions={}
    count=panel['status'].get('history',0)
    if count:
        assert all(not any(r['repeat']) for r in panel['rows']if r['status']=='price')
        omissions={'unknown_history':count,
          'neutral_unpriced':panel['status'].get('price',0),
          'missing_average_to_zero_effect_pp':-n*PP*effect/count,
          'missing_average_to_zero_excess_pp':-n*PP*(effect-null)/count}
    decomposition={k:Q(v)*PP for k,v in actual['decomposition'].items()}
    return dict(rows=n,total_picks=2*n,primary_original_pp=PP*orig,
        primary_skip_pp=PP*skip,uniform_skip_pp=PP*(orig+null),
        effect_pp=PP*effect,uniform_effect_pp=PP*null,excess_pp=PP*(effect-null),
        raw_pp=PP*raw,avoided_proportional_and_floor_pp=PP*spread,avoided_fixed_pp=PP*fixed,
        conditional=decomposition,changes_micro_by_name=totals,skipped_micro_by_name=skipped,
        largest_name_muted=sum(totals.values())-max(totals.values()),total_micro=sum(totals.values()),
        missing_diagnostic=omissions,exact={k:exact(complete,actual['matching'][k],k) for k in ('pair','pair_half')})

if __name__=='__main__':
    data=(D/'weekly-results.json').read_bytes()
    assert sha256(data).hexdigest()==SOURCE
    result=dict(source=SOURCE,
        status='Post-result sensitivity on fixed schedules. No synthetic price imputation. No order, wallet return or probability claims.',
        panels={p:diagnose(v) for p,v in json.loads(data)['panels'].items()})
    report=(json.dumps(result,indent=2,default=float)+'\n').encode()
    dest=D/'weekly-sensitivity.json'
    if dest.exists():assert dest.read_bytes()==report
    else:
        with dest.open('xb') as f:f.write(report)
    print(sha256(report).hexdigest())
    for p,v in json.loads(report)['panels'].items():print(p,v)
