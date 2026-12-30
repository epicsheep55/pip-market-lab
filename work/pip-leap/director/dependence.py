"""Post hoc dependence accounting under Dependence.md. Closed files only."""
from collections import Counter,defaultdict
from fractions import Fraction as Q
from itertools import product
from statistics import median
from pathlib import Path
from hashlib import sha256
from decimal import Decimal
import csv
import json
import io

D=Path(__file__).resolve().parent
ROOT=D.parent/'architecture'/'handoffs'
FIRST={
  "tick": [
    "tick-06.json",
    "2d9cb49ee01ae94ff3a5eb34d005871bd46ca41edf71a379548a0b7062664168"
  ],
  "flags": [
    "flags-06.csv",
    "eb2af466bbeaa972a395875b1e5782ad11a17d322804bcc0ffe57f93943afdda"
  ],
  "public": [
    "public-10.json",
    "ae9e66b08eca6c7e104073530abc2db02b2b853304333e26ad34a741855d8808"
  ],
  "floors": [
    "floors-10.json",
    "afe876ac99e67c1cff5506c2575d4234b83132ec53e8c01ffbfa61ac6fccf2ca"
  ],
  "repeats": [
    "repeats-10.json",
    "2648661944f3b6b471736d5ddf1422631d4f12183c662416892abe84c5fa8d67"
  ]
}
SECOND={
  "tick": [
    "tick-10.json",
    "80b31a8413e125d8a2cc34e1a000ea5ef51b64a1703c967882b152f509a6abaa"
  ],
  "flags": [
    "flags-10.csv",
    "ff898fce9e61ac5cbb906f39436d3781486f8151c7f7f0f71cea3cfc0ae165a6"
  ],
  "public": [
    "public-14.json",
    "5f76036b1c50140e1a699b05c0bd8569a121e677452a3ba604e6409aaf2f7cbc"
  ],
  "floors": [
    "floors-14.json",
    "145b0c6af1b28de73e45639e18e3024bb17abdbff513489a84f81c4d645270af"
  ],
  "repeats": [
    "repeats-14.json",
    "cd25d8ca9717bce3c6196248e55cfdb6f7f2042d9947b6d34f4cbefe1549472c"
  ]
}
EPS=Q(1,10**9)


def read_all(manifest):
    files={}
    for key,(name,expected) in manifest.items():
        data=(ROOT/name).read_bytes()
        assert sha256(data).hexdigest()==expected,name
        files[key]=(list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'))))
                    if name.endswith('.csv')else json.loads(data,parse_float=Q))
    return files


def mean(z):
    z=list(z)
    return sum(z,Q(0))/len(z) if z else None


def close(x,y):
    assert (x is None and y is None) or abs(x-y)<EPS,(x,y)


def r(ask,bid):
    if bid is None or bid=='':
        return None
    assert Q(ask)>0 and Q(bid)>0
    return 100*(Q(bid)*499/(500*Q(ask))-1)


def prefix(old,new):
    for k in ('flags',):
        assert old[k]==new[k][:len(old[k])]
    for k,sub in (('public','records'),('public','sources'),('tick','timing_rows'),
                 ('floors','by_slot'),('repeats','outcomes')):
        assert old[k][sub]==new[k][sub][:len(old[k][sub])]
    assert old['repeats']['analysis']['records']==new['repeats']['analysis']['records'][:2]


def rows(p):
    ticks=[]
    leaders=[]
    top=[]
    mask='MARKET_RISK LIQUIDITY_DATA TURNOVER ACTIVITY DIRECTION RANGE_POSITION VWAP OVEREXTENSION BEST_BID BEST_ASK CHANGE_5M CHANGE_15M'.split()
    for f in p['flags']:
        if f['flag']!='YES':
            assert f['flag']=='NO'and int(f['yes'])==9
            continue
        votes=[f[q]for q in mask]
        assert votes.count('YES')==int(f['yes'])>=10 and votes[:2]==['YES','YES']
        assert set(votes)<={'YES','NO'}
        n=r(f['ask'],f['later_bid'])
        close(n,Q(f['net_pct']) if f['net_pct'] else None)
        ticks.append(dict(start=int(f['start']),team=f['team'],base=f['base'],
            pair=f['base']+f['quote'],quote=f['quote'],score=int(f['yes']),net=n,
            minimum=Q(f['minimum'])if f['minimum']else None,ask=Q(f['ask'])))
    for z in p['public']['records']:
        if z['comparison']!='cash':
            continue
        n=r(z['ask'],z['later_bid'])if z['status']=='priced'else None
        close(n,z['net'])
        q=z['quote']
        assert z['asset'].endswith(q)
        leaders.append(dict(start=z['slot']+1,team=z['category'],base=z['asset'][:-len(q)],
            pair=z['asset'],quote=q,score=z['yes'],net=n,minimum=z['minimum'],ask=z['ask']))
    for pick in p['tick']['timing_rows']:
        if not pick.get('symbol'):
            continue
        c=[row for row in ticks if row['start']==pick['slot']+1]
        [winner]=[x for x in c if (x['pair'],x['team'])==(pick['symbol'],pick['team'])]
        assert max(w['score'] for w in c)==winner['score']==pick['yes']
        close(winner['ask'],pick['ask'])
        close(winner['net'],(pick['original']or{}).get('net'))
        top.append(dict(**winner,ambiguous_top=sum(w['score']==winner['score']for w in c)>1))
    for pack in (ticks,leaders,top):
        assert len(pack)==len({(x['start'],x['team'],x['pair'])for x in pack})
    assert len({x['start']for x in top})==len(top)
    assert {x['start']for x in ticks}=={x['start']for x in top}
    return ticks,leaders,top


def by_start(rows):
    d=defaultdict(list)
    for x in rows:
        if x['net'] is not None:
            d[x['start']].append(x['net'])
    return {i:mean(v)for i,v in sorted(d.items())}


def basic(rows):
    av=by_start(rows)
    return dict(members=len(rows),priced=sum(x['net']is not None for x in rows),
                starts=len(av),value=mean(av.values()))


def fixed_arm(rows,lo,hi):
    sub=[x for x in rows if lo<=x['start']<=hi]
    full=basic(sub)
    marks=[x for x in sub if x['net']is not None]
    by=by_start(marks)
    weights=Counter(x['start']for x in marks)
    contribution=defaultdict(Q)
    masses=defaultdict(Q)
    for x in marks:
        w=Q(1,len(by)*weights[x['start']])
        contribution[x['base']]+=w*x['net']
        masses[x['base']]+=w
    if marks:
        assert sum(contribution.values())==full['value'] and sum(masses.values())==1
    drop={}
    for field in ('start','base','pair','team'):
        drop[field]={key:basic([x for x in sub if x[field]!=key]) for key in sorted({x[field]for x in sub})}
    joint=[dict(removed_start=i,removed_base=s,**basic([x for x in sub if x['start']!=i and x['base']!=s]))
           for i,s in product(sorted(drop['start']),sorted(drop['base']))]
    available=[x for x in joint if x['value']is not None]
    count=Counter('positive' if x['value']>0 else('negative' if x['value']<0 else 'zero')for x in available)
    return dict(first=lo,last=hi,scheduled=hi-lo+1,**full,
        offered_starts=len(set(x['start'] for x in sub)),
        starts_without_members=[i for i in range(lo,hi+1)if not any(x['start']==i for x in sub)],
        original_minimum_above=sum(x['minimum']is not None and x['minimum']>Q(82,100)for x in sub),
        unknown_minimum=sum(x['minimum']is None for x in sub),
        minimum_parity_only=True,by_start=by,
        pooled=mean(x['net']for x in marks),median_start=median(by.values())if by else None,
        positive_starts=sum(v>0 for v in by.values()),positive_rows=sum(x['net']>0 for x in marks),
        base_contribution=dict(contribution),base_weight=dict(masses),drop=drop,
        joint=dict(unsupported=len(joint)-len(available),covered=len(available),signs=count,
                   minimum=min(available,key=lambda x:x['value'],default=None),
                   maximum=max(available,key=lambda x:x['value'],default=None),tests=joint))


def peers(ticks,top,lo,hi):
    gaps={}
    singleton=[]
    missing=[]
    nonunique=[]
    for w in top:
        i=w['start']
        if not lo<=i<=hi:
            continue
        candidates=[x for x in ticks if x['start']==i]
        if w['ambiguous_top']:
            nonunique.append(i)
        if len(candidates)<=1:
            singleton.append(i)
        elif any(x['net']is None for x in candidates):
            missing.append(i)
        else:
            others=[x['net']for x in candidates if (x['team'],x['pair'])!=(w['team'],w['pair'])]
            assert len(others)==len(candidates)-1
            gaps[i]=w['net']-mean(others)
    return dict(n=len(gaps),mean=mean(gaps.values()),gaps=gaps,
                drop={i:mean(v for j,v in gaps.items()if i!=j)for i in gaps},
                tied_top_score_at=nonunique,singleton=singleton,unpriced=missing)


def study():
    old=read_all(FIRST)
    new=read_all(SECOND)
    prefix(old,new)
    ticks,leaders,top=rows(new)
    assert rows(old)==tuple([x for x in values if x['start']<=last]
                            for values,last in [(ticks,6),(leaders,10),(top,6)])
    outputs={}
    for group,t0,t1,p0,p1 in (('first',1,6,1,10),('added',7,10,11,14),('all',1,10,1,14)):
        outputs[group]=dict(tick=fixed_arm(ticks,t0,t1),public=fixed_arm(leaders,p0,p1),
           top=fixed_arm(top,t0,t1),top_vs_other_flags=peers(ticks,top,t0,t1))
    for block,release in (('first',old),('all',new)):
        view=outputs[block]
        x=next(y for y in release['public']['comparisons'] if y['comparison']=='cash')
        close(view['tick']['value'],release['tick']['outcomes']['flags']['overall']['net'])
        close(view['public']['value'],x['net'])
        close(view['top']['value'],release['tick']['timing']['all']['all_original']['mean'])
    return outputs


def run():
    contract=sha256((D/'Dependence.md').read_bytes()).hexdigest()
    assert contract=='ad7e8b59350f0b9beebf91a806b83bb15f10ea92211b274a8cdc189235685df0'
    out=study()
    report=dict(method_sha256=contract,unit='percentage points',inputs=[FIRST,SECOND],
        limits='Independent weighting on released price records. No cross-clock match or inferred execution. Not independent replications.',
        results=out)
    data=(json.dumps(report,indent=2,default=lambda v:round(float(v),12))+'\n').encode()
    dest=D/'dependence-14.json'
    if dest.exists():assert data==dest.read_bytes()
    else:
        with dest.open('xb')as f:f.write(data)
    print(dest.name,sha256(data).hexdigest())
    for group,obj in json.loads(data)['results'].items():
        for arm in ('tick','top','public'):
            d=obj[arm]
            print(group,arm,d['value'],d['pooled'],d['positive_starts'],d['positive_rows'],
                  d['members'],d['joint']['signs'])
            for f in ('start','base'):
                a=[(r['value'],k) for k,r in d['drop'][f].items() if r['value']is not None]
                if a: print(f,min(a),max(a))
        print('top vs others',obj['top_vs_other_flags']['n'],obj['top_vs_other_flags']['mean'])


if __name__=='__main__':
    run()
