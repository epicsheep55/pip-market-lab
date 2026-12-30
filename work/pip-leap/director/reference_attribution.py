"""Price-only, post hoc attribution on a single named public release.

All source rows are already selected. The gap calculations do not prove the
upstream selection, marks or availability of any order.
"""
from collections import defaultdict,Counter
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json

KEYS=('slot','category','asset','quote')
SAME=('ask','bid','later_bid','yes','minimum')
NAMES=('cash','rank','clearedMean','random')
FIELDS=('leader','cleared','seeded','passing','rank','set_gap','draw_gap','seeded_gap')
D=Path(__file__).resolve().parent


def key(r):
    return tuple(r[k] for k in KEYS)


def avg(xs):
    xs=list(xs)
    return sum(xs,F(0))/len(xs) if xs else None


def eq(x,y):
    assert abs(x-y)<F(1,10**9),(x,y)


def weighted(rows,measure):
    by=defaultdict(list)
    for x in rows:
        if x[measure] is not None:
            by[x['start']].append(x[measure])
    return avg(avg(v) for v in by.values())


def totals(rows):
    if not rows:
        return None
    metrics={field:weighted(rows,field)for field in FIELDS}
    v=metrics
    assert v['leader']==v['cleared']+v['set_gap']+v['rank']
    assert v['seeded_gap']==v['rank']+v['set_gap']+v['draw_gap']
    assert v['leader']==v['seeded']+v['seeded_gap']
    return dict(n=len(rows),starts=len(set(x['start']for x in rows)),**metrics)


def conditional(rows,field):
    weight=Counter(x['start']for x in rows)
    kept=[x for x in rows if x[field] is not None]
    return dict(n=len(kept),starts=len(set(x['start']for x in kept)),
                original_weight=sum((F(1,weight[x['start']]*len(weight))for x in kept),F(0)),
                equal_start_mean=weighted(kept,field))


def sets(R,C,S):
    if any(not row['peers']or row['absent_peers']for row in (R,C,S)):
        return None
    passers,cleared,chosen=[set(x['peers'].split()) for x in (R,C,S)]
    for peers,row in zip((passers,cleared,chosen),(R,C,S)):
        assert len(peers)==row['count']==len(row['peers'].split())
    assert R['asset'] in passers and passers<=cleared and chosen<=cleared
    assert len(chosen)==1 and all(x.endswith(R['quote']) for x in cleared)
    assert bool(S['self_draw'])==(R['asset'] in chosen)
    return passers,cleared,chosen


def make_row(L,R,C,S):
    for r in (R,C,S):
        assert key(r)==key(L)
        assert all(r[z]==L[z] for z in SAME)
    leader=100*(F(499,500)*L['later_bid']/L['ask']-1)
    eq(leader,L['net'])
    rank,whole,seedgap=R['net'],C['net'],S['net']
    for x in (R,C,S):
        eq(x['gross']*F(499,500),x['net'])
        eq(x['gross']*F(199,200),x['stress'])
    row=dict(start=L['slot']+1,team=L['category'],asset=L['asset'],quote=L['quote'],
             leader=leader,seeded=leader-seedgap,passing=leader-rank,cleared=leader-whole,
             rank=rank,set_gap=whole-rank,draw_gap=seedgap-whole,seeded_gap=seedgap,
             pass_n=None,clear_n=None,other_pass_gap=None,nonpassing_gap=None,
             self_draw=S['self_draw'])
    if S['self_draw']:
        eq(seedgap,0)
    members=sets(R,C,S)
    if members is not None:
        p,c,d=map(len,members)
        row.update(pass_n=p,clear_n=c)
        if p==1:
            eq(rank,0)
        else:
            row['other_pass_gap']=F(p,p-1)*rank
        if p==c:
            eq(whole,rank)
        else:
            row['nonpassing_gap']=F(c,c-p)*(whole-rank)
    return row


def attribution(packet):
    by={w:{} for w in NAMES}
    for item in packet['records']:
        arm=item['comparison']
        if arm in by:
            ident=key(item)
            assert ident not in by[arm]
            by[arm][ident]=item
    keys=set(by['cash'])
    assert all(set(d)<=keys for d in by.values())
    rows=[]
    missing=[]
    observations={}
    for k in sorted(keys):
        pack=[by[a].get(k) for a in NAMES]
        absent=[a for a,r in zip(NAMES,pack) if not r or r['status']!='priced']
        if absent:
            missing.append(dict(entry=k,unavailable=absent))
            continue
        rows.append(make_row(*pack))
    common=totals(rows)
    source={x['comparison']:x for x in packet['comparisons']}
    for arm,d in by.items():
        priced=[dict(start=a['slot']+1,v=a['net']) for a in d.values()if a['status']=='priced']
        val=weighted(priced,'v')
        if val is not None:
            eq(val,source[arm]['net'])
        estimand=None if not common else dict(cash=common['leader'],rank=common['rank'],
              clearedMean=common['leader']-common['cleared'],random=common['seeded_gap'])[arm]
        observations[arm]=dict(n=len(priced),all_priced=val,joint=estimand,
                 joint_less_full=None if estimand is None else estimand-val)
    def sans(axis):
        return {a:totals([r for r in rows if r[axis]!=a])for a in sorted(set(r[axis]for r in rows))}
    return dict(scheduled=packet['starts'],leaders=len(keys),common=common,
        absent=missing,arms=observations,comparisons={
            'to_other_passers':conditional(rows,'other_pass_gap'),
            'pass_to_nonpassing':conditional(rows,'nonpassing_gap')},
        self_draws=sum(bool(r['self_draw'])for r in rows),
        complete_membership=sum(r['pass_n'] is not None for r in rows),
        excluding_start=sans('start'),excluding_category=sans('team'),cells=rows)


def export(packet):
    result=attribution(packet)
    result.update(label='Exploratory arithmetic on matched public leader records',
                  scope='All returns and differences in percentage points. Components do not identify one additional vote or a fill.')
    source=(D/'Reference-attribution.md').read_bytes()
    result['method_sha256']=sha256(source).hexdigest()
    out=(json.dumps(result,indent=2,default=lambda x:round(float(x),12))+'\n').encode()
    output=D/f"reference-{packet['starts']:02d}.json"
    if output.exists():
        assert output.read_bytes()==out
    else:
        with output.open('xb') as handle:
            handle.write(out)
    print(output.name,sha256(out).hexdigest())
    data=json.loads(out)
    for f in ['common','comparisons','self_draws','complete_membership']:
        print(f,data[f])
    for axis in ('excluding_start','excluding_category'):
        values=[w for w in data[axis].values()if w]
        for key in ('leader','rank','set_gap','draw_gap','seeded_gap'):
            a=[v[key]for v in values]
            if a:print(axis,key,min(a),max(a))


if __name__=='__main__':
    from released_09 import nine
    export(nine)
