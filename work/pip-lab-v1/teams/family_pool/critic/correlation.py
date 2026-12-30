"""PIP-189 invented feature tuples and exact duplicate scoring checks."""
from fractions import Fraction


def correlated(features):
    """Only compare three ranks. Synthetic rows contain 24h, 6h, z score, RSI."""
    ready={name:values for name,values in features.items() if values is not None}
    if len(ready)<4:
        return None
    breadth=Fraction(sum(row[0]>0 for row in ready.values()),len(ready))
    up={name:p for name,(p,s,_,__) in ready.items() if p>0 and s>0}
    down={name:-z for name,(_,__,z,rsi) in ready.items() if z<=-1.75 and rsi<.40}
    adaptive={}
    for name,(p,s,z,rsi) in ready.items():
        if breadth>=Fraction(3,5) and min(p,s)>0:
            adaptive[name]=p
        if breadth<=Fraction(2,5) and z<=-1.75 and rsi<.40:
            adaptive[name]=-z
    winner=lambda group:min(group,key=lambda asset:(-group[asset],asset),default=None)
    return dict(momentum=winner(up),reversion=winner(down),adaptive=winner(adaptive),
                breadth=str(breadth),same_up=bool(up) and up==adaptive,same_down=bool(down) and down==adaptive)


def checks():
    positive=(.01,.02,.40,.70)
    negative=(-.02,-.01,-1.75,.39)
    flat=(0.,0.,0.,.50)
    sample=dict(E=negative,D=negative,C=positive,B=positive,A=positive)
    up=correlated(sample)
    down=correlated(sample|dict(C=flat))
    assert up['breadth']=='3/5' and up['same_up'] and up['momentum']==up['adaptive']=='A'
    assert down['breadth']=='2/5' and down['same_down'] and down['reversion']==down['adaptive']=='D'
    assert correlated({**sample,'E':None,'D':None}) is None
    assert correlated(dict(A=positive,B=positive,C=negative,D=negative,E=None))['adaptive'] is None
    assert correlated(dict(reversed(list(sample.items()))))==up
    return dict(high_breadth=up,low_breadth=down,under_four_ineligible=True,
                one_missing_excluded_from_breadth=True,tied_scores_use_lexical_order=True)
