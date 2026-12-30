"""Independent synthetic feature subset for the three partially duplicated scores."""
from ast import parse,walk,If,unparse
from pathlib import Path
from math import nextafter,inf


def guard():
    # Read source syntax only. No execution or import of original engine code.
    text=(Path(__file__).resolve().parents[3]/'engine'/'rules.py').read_text(encoding='utf8')
    branches=sorted(unparse(n.test) for n in walk(parse(text)) if isinstance(n,If))
    tests=('a == 9 and z <= -1.75 and (rsi < 0.4)',
           'breadth <= 0.4 and z < -1.75 and (rsi < 0.4)',
           'a == 1 and r24 > 0 and (r6 > 0)',
           'breadth >= 0.6 and r24 > 0 and (r6 > 0)')
    plain=lambda t:t.replace('(','').replace(')','').replace(' ','')
    assert set(map(plain,tests))<=set(map(plain,branches))


def ranks(values):
    all_rows={k:v for k,v in values.items() if v is not None}
    n=len(all_rows)
    if n<4:
        return None
    up=sum(p>0 for p,s,z,r in all_rows.values())
    momentum={}
    reversion={}
    adaptive={}
    for key,(p,s,z,rsi) in all_rows.items():
        if p>0 and s>0:
            momentum[key]=p
        if z<=-1.75 and rsi<.4:
            reversion[key]=-z
        if up*5>=3*n and p>0 and s>0:
            adaptive[key]=p
        if up*5<=2*n and z< -1.75 and rsi<.4:
            adaptive[key]=-z
    def leader(scores):
        return min(scores,key=lambda k:(-scores[k],k),default=None)
    return dict(positive=up,available=n,momentum=leader(momentum),
                reversion=leader(reversion),adaptive=leader(adaptive),
                identical_up=bool(momentum) and adaptive==momentum,
                identical_down=bool(reversion) and adaptive==reversion)


def checks():
    guard()
    positive=(.01,.02,.4,.7)
    flat=(0,0,0,.5)
    def down(z,rsi=.39):
        return (-.02,-.01,z,rsi)
    inside=down(nextafter(-1.75,-inf))
    edge=down(-1.75)
    outside=down(nextafter(-1.75,inf))
    base=dict(E=inside,D=inside,C=flat,B=positive,A=positive)
    upper=ranks(base|dict(C=positive))
    lower=ranks(base)
    equality=ranks(base|dict(D=edge,E=edge))
    assert upper['adaptive']==upper['momentum']=='A' and upper['identical_up']
    assert lower['adaptive']==lower['reversion']=='D' and lower['identical_down']
    assert equality['reversion']=='D' and equality['adaptive'] is None
    mixed=ranks(base|dict(D=edge))
    assert mixed['adaptive']==mixed['reversion']=='E' and not mixed['identical_down']
    for x in (outside,down(-2,.40)):
        v=ranks(base|dict(D=x,E=x))
        assert v['reversion'] is v['adaptive'] is None
    assert ranks(base|dict(D=None,E=None)) is None
    assert ranks(base|dict(C=None))['adaptive'] is None
    assert ranks(dict(reversed(list(base.items()))))==lower
    return dict(high_breadth=upper,low_breadth=lower,at_threshold=equality,
                mixed_boundary=mixed,checked_static_conditions=True,
                next_float_each_side=True,missing_excluded=True,
                minimum_four=True,alphabetical_tie=True,strict_rsi=True)
