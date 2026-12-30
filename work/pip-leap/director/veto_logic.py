"""Exhaustive synthetic role-count checks. No data files or market inputs."""
from itertools import product
from collections import Counter,defaultdict

def check():
    feasible=set()
    seven=Counter()
    totals=defaultdict(set)
    conditional=defaultdict(set)
    masks=0
    for old in product((0,1),repeat=9):
        y=sum(old)
        k=sum(old[:2])
        h=sum(old[:6])
        risk=old[:2]
        feasible.add((y,risk))
        if y>=7:seven[risk]+=1
        for replacement in product((0,1),repeat=3):
            t=h+sum(replacement)
            totals[y,k].add(t)
            conditional[y,k,h].add(t)
            masks+=1
    for risk in product((0,1),repeat=2):
        assert seven[risk]==(1,8,29)[sum(risk)]
        assert {y for y,r in feasible if r==risk}==set(range(sum(risk),sum(risk)+8))
    assert sum(seven.values())==46
    assert (len(feasible),len(totals))==(32,24)
    for (y,k),possible in totals.items():
        lo=max(k,y-3); hi=min(y,k+4)
        assert possible==set(range(lo,hi+4))
        maybe=[conditional[y,k,h]for h in range(lo,hi+1)]
        assert set.intersection(*maybe)==set(range(hi,lo+4))
        for h in range(lo,hi+1):
            assert conditional[y,k,h]==set(range(h,h+4))
    # Within-token trends can reverse while every displayed total stays fixed.
    for i,a,b in [(-1,((9,1),(18,72)),((72,18),(1,9))),
                  (1,((7,3),(20,70)),((70,20),(3,7)))]:
        assert [sum(v[0]for v in block)for block in (a,b)]==[27,73]
        assert [sum(sum(v)for v in block)for block in (a,b)]==[100,100]
        assert all(min(v)>0 for v in a+b)
        assert all(i*(y[0]*sum(x)-x[0]*sum(y))>0 for x,y in zip(a,b))
    return dict(assignments=masks,allowed_named_risk_cells=len(feasible),
                allowed_risk_count_cells=len(totals),logical_seven_plus=sum(seven.values()),
                both_risks_within_seven=seven[(1,1)],opposite_repeated_token_examples=2)

if __name__=='__main__':print(check())
