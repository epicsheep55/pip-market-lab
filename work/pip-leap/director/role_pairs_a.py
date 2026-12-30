"""Coarse partial identification before the detailed Readiness supplement.

This intentionally omits the later published joint signatures. It describes
how the earlier marginal totals alone could mislead. Use support_a_check.py
for the refined bounds. Repeated reviews are not independent samples.
"""
from fractions import Fraction as F
from collections import Counter


def check_association():
    # x of 3 Rug-negative, score-three rows have liquidity approval.
    # y of those x lack Migration. Within each compressed table, assign
    # only the singleton V or W rows freely. Both always remain both.
    examples=[]
    bounds=[]
    for x in range(4):
        for y in range(x+1):
            # Total W approvals on the Rug-pass subset, including paired rows.
            for w_r in range(3,77):
                # Three Rug-pass rows already have both. Six counted pairs
                # precede any assignment among the Rug-failed rows.
                v_r=171+x-w_r
                cells=[
                    [0,0,0,0,494],
                    [1,0,0,0,1619+x],[0,0,1,0,17-x],[0,1,0,0,1],
                    [1,0,1,0,76-x+y],[0,0,2,0,3+x-y],[1,1,0,0,659],
                    [1,0,2,0,3-x],[1,0,1,1,x-y],[0,0,2,1,y],
                    [1,1,0,1,36-x],[1,1,1,0,157+x],
                    [1,1,1,1,8],[1,1,2,0,3]]
                w_left=[82-w_r-6,w_r-3]
                table=[]
                for m,r,p,l,n in cells:
                    if p==1:
                        w_only=min(w_left[r],n)
                        w_left[r]-=w_only
                        table.extend([(m,r,0,1,l,w_only),(m,r,1,0,l,n-w_only)])
                    else:
                        table.append((m,r,p//2,p//2,l,n))
                assert not any(w_left)
                def tally(fn):
                    return sum(q*fn(m,r,v,w,l) for m,r,v,w,l,q in table)
                assert sum(t[-1]for t in table)==3076
                assert all(z[-1]>=0 for z in table)
                assert [sum(t[j]*t[-1] for t in table) for j in range(5)]==[2561,864,194,82,44]
                assert tally(lambda m,r,v,w,l:v*w)==9
                assert tally(lambda m,r,v,w,l:r*v*w)==3
                assert tally(lambda m,r,v,w,l:v*r)==v_r
                assert tally(lambda m,r,v,w,l:w*r)==w_r
                assert tally(lambda m,r,v,w,l:m*r)==863
                scores=Counter()
                for m,r,v,w,l,n in table:
                    scores[m+r+v+w+l,r]+=n
                assert scores==Counter({(0,0):494,(1,0):1636,(1,1):1,
                                         (2,0):79,(2,1):659,(3,0):3,(3,1):193,(4,1):11})
                # Expected overlap under independent uniform reassignment of
                # W conditional on fixed subgroup margins, not a p-value.
                baseline=F(w_r*v_r,864)
                bounds.append(baseline)
                if (x,y)==(0,0) and w_r in (3,76):
                    examples.append(dict(
                        yes_rug=864, yes_volume_among_rug=v_r, yes_whale_among_rug=w_r,
                        observed_pair_among_rug=3, expected_joint=str(baseline)))
    assert len(bounds)==740 and min(bounds)<3<max(bounds)
    return dict(feasible_aggregate_reconstructions=len(bounds), examples=examples,
                count_benchmark_bounds=(str(min(bounds)),str(max(bounds))))


if __name__=="__main__":
    print(check_association())
