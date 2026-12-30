"""Rebuild the released repeat subset from selected leaders, without any raw reads.

Entry labels in the public handoff are zero based. Repeat windows are one based.
Only closed, complete, priced populated prefixes support this independent check.
"""
from released_08 import D,read,eight,g,audit,validate,mean,cash,exact
from collections import Counter,defaultdict
from fractions import Fraction as Q
from hashlib import sha256
from itertools import combinations,product
from math import comb
from random import Random
import json

nine=read('public-09.json','8e702d7ac7d8d6954de05817a6af50ddb909a545b75fa70731655189454becde')
h=read('floors-09.json','67d58b544bc490a1359b726adfb69b1aeb08c52b350b4397aa56ab3ab4f528f2')
rep=read('repeats-09.json','92d4fcb7ad49aac02eaf9dc1817486b1355c619c8b495ca21bae2131af3973d9')
assert nine['records'][:len(eight['records'])]==eight['records']
assert nine['sources']==h['sources'] and nine['sources'][:16]==eight['sources']
assert h['by_slot'][:8]==g['by_slot']


TEAMS='majors networks scaling defi ai infrastructure gaming payments memes'.split()


def base(row):
    assert row['quote'] and row['asset'].endswith(row['quote'])
    value=row['asset'][:-len(row['quote'])]
    assert value
    return value


def repeat(packet,study):
    assert study['teams']==TEAMS and not study['issues']
    assert packet['starts']==study['last']
    byslot=defaultdict(list)
    for r in packet['records']:
        if r['comparison']=='cash':
            assert r['status']=='priced'
            byslot[1+r['slot']].append(r)
    records={r['start']:r for r in study['analysis']['records']}
    assert set(records)==set(range(9,study['last']+1))
    result=[]
    for i in sorted(records):
        leaders=sorted(byslot[i],key=lambda x:TEAMS.index(x['category']))
        assert len(leaders)==len(set(r['category']for r in leaders))
        match=records[i]
        k=len(leaders)
        assert k==match['weight_denominator']==len(match['leaders']) and k>0
        marks=[]
        skipped=[]
        fresh=[]
        events=[]
        for row,y in zip(leaders,match['leaders'],strict=True):
            assert all(row[q]==y[q] for q in ('quote','ask','category','yes'))
            assert row['later_bid']==y['bid'] and base(row)==y['base']
            past=[(d,p)for d in (1,2)for p in byslot[i-d]
                  if p['category']==row['category'] and base(p)==base(row)]
            distances=[d for d,p in past]
            changed=any(row['quote']!=p['quote'] for d,p in past)
            assert bool(past)==y['repeat'] and sorted(distances)==sorted(y['distance'])
            assert changed==y['quote_switch']
            v=cash(row)
            exact(v,y['net'])
            marks.append(v)
            (skipped if past else fresh).append(v)
            events.append(dict(name=base(row),team=row['category'],quote_switch=changed,
                               distances=distances,net=v))
        m=len(skipped)
        assert m==match['skipped']
        actual=-sum(skipped,Q(0))/k
        expected=-mean(marks)*m/k
        all_values=[-sum(values,Q(0))/k for values in combinations(marks,m)]
        assert len(all_values)==comb(k,m) and mean(all_values)==expected
        contrast=mean(fresh)-mean(skipped) if fresh and skipped else None
        assert actual-expected==(contrast or Q(0))*m*(k-m)/k**2
        for f,val in (('original',mean(marks)),('with_cooldown',mean(marks)+actual),
                      ('uniform',expected),('change',actual),('fresh_less_repeat',contrast)):
            exact(val,match[f])
        result.append(dict(start=i,observations=events,skipped=m,count=k,marks=marks,
                           baseline=mean(marks),change=actual,expected=expected,
                           excess=actual-expected,distribution=all_values))
    actual=mean(z['change']for z in result)
    baseline=mean(z['baseline']for z in result)
    expected=mean(z['expected']for z in result)
    total=study['analysis']['total']
    for key,val in (('original',baseline),('expected',expected),('change',actual),
                    ('with_cooldown',baseline+actual),('less_uniform',actual-expected)):
        exact(total[key],val)
    assert total['matched']==len(result)
    assert total['planned']==sum(r['count']for r in result)
    assert total['planned_repeat']==sum(r['skipped']for r in result)
    assert total['within_starts']==sum(0<r['skipped']<r['count']for r in result)
    without={r['start']:mean(s['excess']for s in result if s is not r)for r in result}
    assert len(result)<=2,'Designed for the first two complete starts only'
    joint=Counter(mean(v) for v in product(*(r['distribution']for r in result)))
    assert mean(joint.elements())==expected
    eps=Q(1,10**12)
    above=sum(n for v,n in joint.items() if v>actual+eps)
    ties=sum(n for v,n in joint.items() if abs(v-actual)<=eps)
    sim=study['analysis']['random']
    assert (sim['seed'],sim['trials'])==(17281,10000)
    rng=Random(17281)
    outcomes=Counter()
    for _ in range(10_000):
        value=Q(0)
        for r in result:
            sel=rng.sample(range(r['count']),r['skipped'])
            value-=sum((r['marks'][j]for j in sel),Q(0))/r['count']
        outcomes[value/len(result)]+=1
    exact(mean(outcomes.elements()),sim['mean'])
    assert set(outcomes)<=set(joint)
    assert sum(n for v,n in outcomes.items()if v>actual+eps)==sim['above']
    assert sum(n for v,n in outcomes.items()if abs(v-actual)<=eps)==sim['equal']
    assert sim['above']+sim['equal']==sim['at_least']
    repeated=Counter(e['name']for r in result for e in r['observations']if e['distances'])
    assert set(repeated)==set(total['omit_base'])
    for code,uses in repeated.items():
        keep=mean(-sum((e['net']for e in r['observations']if e['distances'] and e['name']!=code),Q(0))/r['count']for r in result)
        assert uses==total['omit_base'][code]['uses']
        exact(keep,total['omit_base'][code]['without'])
    return dict(baseline=baseline,after=baseline+actual,change=actual,
                mean_uniform=expected,excess=actual-expected,without_start=without,
                support=sum(joint.values()),distinct=len(joint),above=above,ties=ties,
                simulated_at_least=sim['at_least'],simulated_ties=sim['equal'],
                rows=[{k:v for k,v in r.items() if k not in ('marks','distribution')}for r in result])


def emit(n,packet,floors,repeats):
    result=audit(packet,floors)
    result['repeat']=repeat(packet,repeats)
    notes={'public_row_slots':'zero-based','cooldown_start':'one-based','prices':'percentage points',
           'limits':'Recomputes only the published rows. No raw ballots, complete source roster, fills or trading inferred.'}
    result['notes']=notes
    data=(json.dumps(result,indent=2,default=str)+'\n').encode()
    dest=D/f'released-{n:02d}.json'
    if dest.exists():assert dest.read_bytes()==data
    else:
        with dest.open('xb')as f:f.write(data)
    print(sha256(data).hexdigest())
    print({k:float(v) if isinstance(v,Q) else v for k,v in result.items() if k not in
          ('returns','start_weight_by_label','asset_removals','repeat')})
    print({k:float(v) if isinstance(v,Q) else v for k,v in result['repeat'].items() if k!='rows'})


if __name__=='__main__':
    emit(9,nine,h,rep)
