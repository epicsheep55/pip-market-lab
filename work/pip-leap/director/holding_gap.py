"""Exact four-component Holding bridge. Complete schedules only."""
from hold_verify import check,bind,path,names,P,F,positive
from math import prod


def explain(u,v,sales,final):
    assert len(u)==len(v)==len(sales)==8
    assert all(isinstance(a,F)and a>0 for a in u+v)
    assert all(positive(s) for s in [*sales,final])
    r=[a*b for a,b in zip(u,v)]
    g=[1/(a*b)for a,b in zip(v[:-1],u[1:])]
    within,between=prod(r),prod(g)
    held=u[0]*v[-1]
    assert within*between==held
    short_drag=[P*a-y for a,y in zip(r,sales)]
    long_drag=P*held-final
    assert all(d>=0 for d in [*short_drag,long_drag])
    pieces=dict(gap=P*within*(between-1),
                fixed_principal=P*(within-1-sum(x-1 for x in r)),
                pool_shortfall=sum(short_drag)-long_drag,
                charged_pairs_avoided=7*6129)
    total=sum(pieces.values())
    assert total==final+7*P-sum(sales)+7*6129
    interaction=P*(within-1)*(between-1)
    assert P*(between-1)+interaction==pieces['gap']
    return dict(difference=total,parts=pieces,interaction_in_gap=interaction,
                gaps=g,windows=r,held=held)


def audit(released):
    records=list(released)
    frames,digests=bind(records)
    book=check(records)
    assert digests==book['digests']
    if not book['complete']:
        return dict(status='awaiting complete schedule')
    out={}
    for asset in names:
        x=book['results'][asset]
        prof=x['long_minus_eight']
        if prof is None:
            out[asset]=dict(status='unpriced or incomplete')
            continue
        u,v=[],[]
        for i in range(2,10):
            a,b=frames[f'{i}a'],frames[f'{i}b']
            xi,yi=path(asset,a).reserves()
            xo,yo=path(asset,b,False).reserves()
            u.append(yi/xi)
            v.append(yo/xo)
        sales=[r['output']for r in x['rows']if r['kind']=='short']
        [end]=[r['output']for r in x['rows']if r['kind']=='full']
        detail=explain(u,v,sales,end)
        assert detail['difference']==prof['delta']
        out[asset]=dict(status='complete',**detail)
    return out


def tests():
    from random import Random
    from hold_verify_test import full,blank
    samples=full()
    assert audit(samples[:15])==dict(status='awaiting complete schedule')
    for at in (0,1,6,9,15):
        slots=list(samples)
        slots[at]=blank(slots[at][0])
        assert all(x['status']=='unpriced or incomplete'for x in audit(slots).values())
    assert all(x['status']=='complete'for x in audit(samples).values())
    for m,sale in [(125,904577),(80,578929)]:
        prices=[F(100)]*4+[F(m)]*4
        result=explain([1/a for a in prices],prices,[P]*8,sale)
        assert result['difference']==sale-P+42903
        assert result['parts']['fixed_principal']==0
    rng=Random(276)
    for _ in range(400):
        u=[F(rng.randrange(875,1125),1000)for _ in range(8)]
        v=[F(rng.randrange(875,1125),1000)for _ in range(8)]
        short=[int(P*a*b)-rng.randint(0,5000)for a,b in zip(u,v)]
        long=int(P*u[0]*v[7])-rng.randint(0,5000)
        result=explain(u,v,short,long)
        assert result['difference']==long-P-6129-sum(q-P-6129 for q in short)
    print('400 signed rational paths, two reversals, complete, partial and missing-price cases passed.')


if __name__=='__main__':
    tests()
