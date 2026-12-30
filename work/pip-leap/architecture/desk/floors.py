"""Describe stated exchange floors in the released, complete before snapshots only.
This is a coverage diagnostic. No new requests, sizing choices or strategy selection.
"""
from collections import Counter
from fractions import Fraction
from pathlib import Path
import time,sys,hashlib,json,os
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'comparison'))
import compare as c

def check(v):
    if not v:raise ValueError('coverage check')
def level(q):
    if q is None:return 'unknown'
    check(type(q) in (float,int) and q>0)
    m=Fraction(str(q))
    if m<=Fraction('.695606'):return 'within_stress'
    if m<=Fraction('.82'):return 'within_ticket'
    return 'above'
def measures(rows):
    counts=Counter(level(v[4]) for v in rows)
    names=set(v[1] for v in rows);pairs=set(v[2] for v in rows)
    min_known=[q[4] for q in rows if q[4] is not None]
    p=min(min_known,default=None)
    return dict(obs=len(rows),assets=len(names),pairs=len(pairs),slots=len(set(v[0] for v in rows)),
                above=counts['above'],unknown=counts['unknown'],within=counts['within_stress']+counts['within_ticket'],
                within_stress=counts['within_stress'],minimum=p,
                minimum_rows=sum(v[4]==p for v in rows) if p is not None else 0,
                qualifying_pairs=len(set(v[2] for v in rows if level(v[4]).startswith('within'))),
                tiers=[dict(minimum=i,observations=n) for i,n in sorted(Counter(min_known).items())])
def describe(n):
    check(type(n)is int and 1<=n<=60 and time.time()>c.at(n-1)+1100)
    cksum=c.safety()
    x=[];covered=0;held=[];receipts=[]
    for j in range(n):
        for k in c.TYPES:
            d=c.read(j,k,cksum)
            receipts.append(c.dig(c.file(j,k).read_bytes()))
            if k=='before':raw=d
        if raw['state']!='ready':
            held.append(j);continue
        covered+=1
        p=raw['packet'];bases=set()
        for team in p['teams']:
            for r in team['rows']:
                name=r['base'];pair=r['symbol']
                check(pair==name+r['quote'] and r['quote']in ('USDC','USDT') and team['key']==r['team'] and name not in bases)
                bases.add(name)
                x.append((j,name,pair,team['key'],r['min_order'],team['tracking'],r['passed'],r['quote'],bool(team['faults'])))
        check(len(bases)==p['coins'])
    review=json.loads((HERE.parent/'handoffs'/f'public-{n:02d}.json').read_bytes())
    check(receipts==review['sources'])
    floors={(j,pair):v for j,_,pair,_,v,*rest in x}
    for r in review['records']:
        check(floors[r['slot'],r['asset']]==r['minimum'])
    votes=[v for v in x if not v[5]]
    healthy=[v for v in votes if not v[8]]
    result=dict(n=n,before_ready=covered,missed=held,sources=receipts,all=measures(x),voting=measures(votes),
        healthy_voting=measures(healthy),tracking=measures([v for v in x if v[5]]),
        flagged=measures([v for v in healthy if v[6]]),
        by_team={k:measures([v for v in x if v[3]==k])for k in sorted(set(v[3]for v in x))},
        by_quote={k:measures([v for v in x if v[7]==k])for k in ('USDC','USDT')},
        by_slot=[measures([v for v in x if v[0]==j]) for j in range(n)])
    check(sum(v['obs'] for v in result['by_team'].values())==len(x))
    check(result['all']['obs']==result['voting']['obs']+result['tracking']['obs'])
    check(sum(v['above']for v in result['by_slot'])==result['all']['above'])
    return result
def main(n):
    x=describe(n)
    x['code']=c.dig(Path(__file__).read_bytes())
    buf=c.dump(x)
    path=HERE.parent/'handoffs'/f'floors-{n:02d}.json'
    check(path.resolve()==path)
    if path.exists():check(path.read_bytes()==buf)
    else:c.write(path,buf)
    print(n,c.dig(buf),'before ready',x['before_ready'])
    for k in ['all','voting','flagged']:
        s=x[k];print(k,s['assets'],s['pairs'],s['obs'],s['minimum'],s['above'],s['within'],s['unknown'],s['tiers'][:4])
if __name__=='__main__':main(int(sys.argv[1]))
