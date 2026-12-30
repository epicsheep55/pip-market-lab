"""Small synthetic stress and discrepancy checks for the aggregate consistency audit."""
from copy import deepcopy
from itertools import product
from fractions import Fraction as F
from math import floor
from join_arithmetic import clause_cost,crossing,unrounded,validate_cohort,verified,JOIN,SUPPORT

def floors():
    # For each target, construct receipt vectors with fractional ticks.
    tests=0
    for m,D,h in product(range(1,10),[0,1521825],[0,1]):
        H=clause_cost(D)
        u=unrounded(h)
        k=5
        observed=3795561
        for kind in ('positive','flat'):
            row=crossing(k,m,observed,D,h,kind)
            target=row['target']
            residual=(k+m)*H-observed
            ok=(lambda x:x>residual)if kind=='positive'else(lambda x:x>=residual)
            assert ok(target) and not ok(target-1)
            for term,x in [('necessary_mean_pp','target'),('identical_mean_pp','equal_target'),('sufficient_mean_pp','sure_target')]:
                amount=(1+row[term]/100)*u*m
                assert amount==row[x]
                tests+=1
            assert row['target']<=row['equal_target']<=row['sure_target']
            assert m*floor(F(row['equal_target'],m))>=target
            assert m*floor(F(row['equal_target']-1,m))<target
    for m in (2,3,4):
        for frac in product(range(5),repeat=m):
            v=[F(700000)+F(b,5) for b in frac]
            y=sum(map(floor,v))
            assert floor(sum(v))-m+1<=y<=floor(sum(v))
            tests+=1
    return tests

def audit_refusals(raw,support):
    doc=verified(raw,JOIN)['cohorts']['aligned']
    pop=verified(support,SUPPORT)['groups']['aligned']
    validate_cohort(doc,pop)
    checks=0
    for key in ('held','estimated','visible','missing','price','unseen','partition','identity','overlap'):
        change=deepcopy(doc)
        row=change['groups']['complete']
        if key=='held':row['cases'][2]['held']-=5
        if key=='estimated':row['cases'][0]['cents']['mean']='2.9321230000'
        if key=='visible':row['known']+=1
        if key=='missing':row['status']['absent']+=1
        if key=='price':row['pct']['omit2']='37.0000000000'
        if key=='unseen':row['unseen']+=1
        if key=='partition':del change['by_reason']['cost']
        if key=='identity':change['sources']['cost']+=1
        if key=='overlap':row['priced_reference']['aligned']=3
        try:
            validate_cohort(change,pop)
        except ValueError:
            checks+=1
        else:
            raise AssertionError(key)
    return checks

if __name__=='__main__':
    print('Controlled floor checks',floors())
