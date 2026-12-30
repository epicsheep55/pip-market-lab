"""Exact finite-schedule audit on released normalized public leader records only."""
from reference_attribution import D,key,eq,avg
from collections import Counter,defaultdict
from fractions import Fraction as F
from itertools import product
from hashlib import sha256
from math import prod
import json

EPS=F(1,10**9)
DIRECT=('cash','score10','score11','score12')


def mark(row):
    assert row['status']=='priced'
    y=100*(F(row['later_bid'])*F(499,500)/row['ask']-1)
    eq(y,row['net'])
    return y


def menus(report):
    groups=defaultdict(list)
    for r in report['records']:
        groups[r['comparison']].append(r)
    cash_keys=[key(x)for x in groups['cash']]
    rank_keys=[key(x)for x in groups['rank']]
    assert len(set(cash_keys))==len(cash_keys) and len(set(rank_keys))==len(rank_keys)
    if not cash_keys or set(cash_keys)!=set(rank_keys) or any(x['status']!='priced' for x in groups['cash']+groups['rank']):
        return dict(ready=False,why='Missing or unpriced arm')
    by_slot=Counter(x['slot'] for x in groups['cash'])
    prices={}
    origin={}
    for arm in DIRECT:
        for row in groups[arm]:
            if row['status']!='priced':
                continue
            k=key(row)
            y=mark(row)
            if k in prices:
                eq(prices[k],y)
            else:
                prices[k]=y
                origin[k]='own ask and later bid'
    random={key(x):x for x in groups['random']}
    loss=[]
    checks=0
    cells=[]
    sources=Counter()
    for row in groups['rank']:
        k=key(row)
        slot,category,lead,quote=k
        names=row['peers'].split()
        if not names or row['absent_peers']:
            return dict(ready=False,why='Missing reported membership')
        assert len(set(names))==len(names)==row['count']
        assert lead in names and all(x.endswith(quote)for x in names)
        keys=[(slot,category,x,quote) for x in names]
        chosen=random.get(k)
        if chosen and chosen['status']=='priced':
            assert len(chosen['peers'].split())==1
            name=chosen['peers'].strip()
            if name in names:
                j=(slot,category,name,quote)
                net=prices[k]-chosen['net']
                if j in prices:
                    eq(prices[j],net)
                    checks+=1
                else:
                    prices[j]=net
                    origin[j]='same-row seeded gap'
        missing=[j for j in keys if j not in prices]
        family=len(names)*(prices[k]-row['net'])
        known=sum((prices[j] for j in keys if j in prices),F(0))
        if not missing:
            eq(known,family)
        elif len(missing)==1:
            prices[missing[0]]=family-known
            origin[missing[0]]='single residual from published passing gap'
        else:
            loss.append((slot+1,category,len(missing)))
            continue
        eq(avg(prices[j] for j in keys),prices[k]-row['net'])
        assert all(prices[j]>-100 for j in keys)
        weight=F(1,len(by_slot)*by_slot[slot])
        cells.append(dict(start=slot+1,team=category,weight=weight,leader=lead,
            marks={j[2]:prices[j] for j in keys},provenance={j[2]:origin[j] for j in keys}))
        sources.update(origin[j]for j in keys)
    if loss:
        return dict(ready=False,why='Multiple residuals',cells_incomplete=loss)
    assert sum(x['weight']for x in cells)==1
    return dict(ready=True,cells=cells,sources=sources,seed_checks=checks)


def comparison(packet):
    out=menus(packet)
    if not out['ready']:
        return out
    cells=out['cells']
    items=[[cell['weight']*v for v in cell['marks'].values()]for cell in cells]
    total=prod(map(len,items))
    actual=sum(cell['weight']*cell['marks'][cell['leader']] for cell in cells)
    observed_rank=actual-sum(avg(v)for v in items)
    summary={x['comparison']:x for x in packet['comparisons']}
    eq(summary['rank']['net'],observed_rank)
    eq(summary['cash']['net'],actual)
    low=sum(min(v) for v in items)
    high=sum(max(v) for v in items)
    output=dict(total=total,low=low,high=high,actual=actual,rank=observed_rank,
                expected=actual-observed_rank,groups=len(items),
                multi=sum(len(v)>1 for v in items),start_count=len({c['start']for c in cells}))
    if total<=100_000:
        single=sum((v[0]for v in items if len(v)==1),F(0))
        larger=[v for v in items if len(v)>1]
        below=tied=above=cash_positive=n=0
        avg_sum=F(0)
        for subset in product(*larger):
            alternative=single+sum(subset,F(0))
            below+=alternative<actual-EPS
            tied+=abs(alternative-actual)<=EPS
            above+=alternative>actual+EPS
            cash_positive+=alternative>EPS
            avg_sum+=alternative
            n+=1
        assert n==total==below+tied+above and tied>=1
        eq(avg_sum/total,actual-observed_rank)
        output.update(below=below,tied=tied,above=above,positive=cash_positive)
    out['summary']=output
    return out


def emit(packet):
    out=comparison(packet)
    out.update(method=sha256((D/'Rank-choice.md').read_bytes()).hexdigest(),
       scope='Conditional, retrospective, equal-start priced marks. No inference about eligibility, live returns, independence or skill.')
    data=(json.dumps(out,indent=2,default=lambda x:round(float(x),12))+'\n').encode()
    target=D/f"rank-choices-{packet['starts']:02d}.json"
    if target.exists():
        assert target.read_bytes()==data
    else:
        with target.open('xb')as f:
            f.write(data)
    print(target.name,sha256(data).hexdigest())
    print({k:v for k,v in json.loads(data).items() if k!='cells'})


if __name__=='__main__':
    from released_09 import nine
    emit(nine)
