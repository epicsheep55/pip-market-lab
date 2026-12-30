"""Synthetic outcome allocations consistent with the two published price summaries.
They make no assertion about actual calendar or asset membership.
"""
from fractions import Fraction as F
from statistics import median
from support_a_check import reconcile


def mean(seq):
    return sum(seq)/len(seq)


def verify(label, low, high, facts):
    all_marks=sorted(low+high)
    assert min(all_marks)>-100
    assert mean(all_marks)==facts["mean"]
    assert median(all_marks)==facts["median"]
    assert mean(all_marks[:-1])==facts["after_removing_one_best"]
    counts=[sum(y>t for y in all_marks)for t in (0,1,4,F(35,2))]
    assert counts==([5,5,4,0] if label=="aligned" else [9,8,6,1])
    return dict(low=mean(low),high=mean(high),pooled=mean(all_marks))


def run():
    facts=reconcile()
    a,b=facts["aligned"], facts["comparison"]
    ah=[F(3,2),F(5),F(5),F(5),a["best"]]
    al=[a["median"]]+[(11*a["mean"]-sum(ah)-a["median"])/5]*5
    bh=[F(5),F(5),b["best"]]
    other=[F(1,2),F(2),F(2),F(9,2),F(9,2),F(9,2)]
    largest_nonpositive=2*b["median"]-min(other)
    bl=[largest_nonpositive]+other
    bl+=[(18*b["mean"]-sum(bh)-sum(bl))/8]*8
    observed_a=verify("aligned",al,ah,a)
    observed_b=verify("comparison",bl,bh,b)
    assert observed_a["low"]<observed_b["low"]
    assert observed_a["high"]<observed_b["high"]
    assert observed_a["pooled"]>observed_b["pooled"]
    return dict(aligned=observed_a, comparison=observed_b)


if __name__=="__main__":
    import json
    print(json.dumps(run(),default=float))
