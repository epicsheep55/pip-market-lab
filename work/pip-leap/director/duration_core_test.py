"""Synthetic tests of the duration contrast and denominator rules."""
from duration_core import *
from dataclasses import replace
from random import Random


def mock(i,group,bids=(500,500,500),minimum=5):
    return Cell(i,group,'leader','TSTUSDT','USDT',10,F(499),
                tuple(F(v)if v is not None else None for v in bids),
                F(minimum)if minimum is not None else None,
                tuple(None if v is not None else 'test omission'for v in bids))


def empty_grid():
    return {(i,g):Cell(i,g,'empty')for i,g in product(STARTS,TEAMS)}


def refuse(fn,*args,**kw):
    try:fn(*args,**kw)
    except ValueError:return
    raise AssertionError('bad fixture accepted')


def manual():
    g=empty_grid()
    x=summarize(g.values())
    assert x['starts']=={'empty':31}
    assert x['matched'][20]['long_minus_short']is None
    t=TEAMS[0]
    alpha=mock(19,t,(499,500,501),F(41,50))
    g[19,t]=alpha
    one=summarize(g.values())['matched'][20]
    assert one['net_versus_cash']==(F(-1,5),0,F(1,5))
    assert one['transitions']=={'loss_to_gain':1}
    assert one['long_minus_short']==F(2,5)and one['without_best']is None
    # Unequal counts ensure a row-weight error cannot pass.
    for name in TEAMS:
        g[20,name]=mock(20,name,(501,500,500),None)
    for j in (0,1,2):
        b=[300,800,900];b[j]=None
        g[21+j,t]=mock(21+j,t,b)
        g[21+j,TEAMS[1]]=mock(21+j,TEAMS[1],(200,300,400))
    g[24,t]=Cell(24,t,'invalid')
    g[24,TEAMS[1]]=mock(24,TEAMS[1])
    x=summarize(g.values())
    assert x['starts']=={'matched':2,'invalid':1,'incomplete':3,'empty':25}
    assert x['missing_by_offset']=={0:1,2:1,11:1}
    assert x['minimum_all']==dict(fits=1,unknown=9,too_high=7)
    assert x['minimum_matched']==dict(fits=1,unknown=9)
    trial=x['matched'][20]
    assert trial['long_minus_short']==F(1,10)and trial['omitted_start']==19
    assert trial['without_best']==F(-1,5) and trial['transitions']['gain_to_flat']==9
    assert trial['disjoint_supported']==1 and trial['disjoint_delta']==F(2,5)
    g[31,t]=mock(31,t,(498,505,500))
    g[43,t]=mock(43,t,(600,550,499))
    best=summarize(g.values())['matched'][20]
    assert best['omitted_start']==19 and best['disjoint_supported']==3
    assert best['transitions']['gain_to_loss']==1 and best['transitions']['loss_to_flat']==1
    refuse(summarize,list(g.values())[:-1])
    refuse(summarize,list(g.values())+[alpha])
    for bad in [dict(start=18),dict(start=50),dict(start=True),dict(votes=9),
                dict(ask=499.),dict(bids=(499,500,501)),dict(quote='USDC'),
                dict(state='invalid'),dict(issues=('stale',None,None))]:
        refuse(replace,alpha,**bad)
    return len(g)


def randomized():
    rng=Random(314560)
    checks=0
    for case in range(25):
        g=empty_grid()
        truth={}
        for i in STARTS:
            terms=[]
            invalid=False
            for t in TEAMS:
                mask=rng.randrange(20)
                if mask==0:
                    invalid=True
                    g[i,t]=Cell(i,t,'invalid')
                elif mask<=6:continue
                else:
                    bids=[rng.randrange(466,531) for _ in range(3)]
                    terms.append(F(bids[2]-bids[0],5))
                    if mask==7:
                        invalid=True
                        bids[rng.randrange(3)]=None
                    g[i,t]=mock(i,t,bids)
            if terms and not invalid:truth[i]=sum(terms)/len(terms)
        mix=list(g.values())
        rng.shuffle(mix)
        z=summarize(mix)['matched'][20]
        assert {i:q['delta']for i,q in z['by_start'].items()}==truth
        assert z['long_minus_short']==(sum(truth.values())/len(truth)if truth else None)
        assert z['omitted_start']==(max(truth,key=truth.get)if truth else None)
        closed=[v for i,v in truth.items()if i in (19,31,43)]
        assert z['disjoint_delta']==(sum(closed)/len(closed)if closed else None)
        checks+=len(g)
    return checks


if __name__=='__main__':print('synthetic seats per grid',manual(),'randomized seats',randomized())
