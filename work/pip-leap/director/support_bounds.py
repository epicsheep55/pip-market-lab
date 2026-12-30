"""Deterministic arithmetic for simple, equally weighted mark changes in percent."""
from fractions import Fraction as F
from statistics import median
import json


def amounts(mean, exbest, mid, priced=11, missing=14, wins=5):
    assert priced==11 and wins==5 and missing==14
    assert mid<0 and exbest<0 and mean>0
    total=priced*mean
    rest=(priced-1)*exbest
    best=total-rest
    # Four of five gains are strictly above four. All five exceed one.
    assert 4<best<=F(35,2)
    assert rest-13<6*mid
    p=723662
    fee=6129
    hurdle=F(100*fee,p)
    charge=p*mean/100
    full=priced+missing
    assert hurdle < 1
    return dict(known_total_pp=total, known_max_percent=best,
                other_four_positive_strictly_above_pp=13,
                missing_average_cash_tie_percent=-total/missing,
                missing_average_ex_fixed_best_tie_percent=-rest/missing,
                full_positive_counts=(wins,wins+missing),
                full_lower_bound_percent=(total-100*missing)/full,
                linear_gain_before_cost_micro=charge, linear_after_cost_micro=charge-fee,
                linear_cost_hurdle_percent=hurdle, linear_median_percent=mid-hurdle,
                missing_average_after_fee_tie_percent=(full*hurdle-total)/missing,
                linear_winner_count=wins)


def partitions(n,largest=11):
    if n==0:
        yield ()
    for size in range(min(n,largest),0,-1):
        for tail in partitions(n-size,size):
            yield (size,)+tail


def identity_example(mean, exbest, mid):
    # Conditional on only these summaries. Extra issuer cross-tabs supersede
    # these possible assignments. No real grouping is asserted.
    s=mean*11
    b=s-10*exbest
    # The sixth ordered value is the median, the seventh value is at
    # most 4, and the remaining four values cannot exceed the known best.
    # Simultaneous component maxima above rank one minimize rank one while
    # preserving the sum. This vector therefore maximizes every top-k sum.
    wide=[s-4*b-4-5*mid]+[mid]*5+[F(4)]+[b]*4
    assert -100<wide[0]<=mid<0<b
    assert sum(wide)==s and median(wide)==mid
    assert sum(v>1 for v in wide)==5 and sum(v>4 for v in wide)==4
    assert sum(2*v>35 for v in wide)==0
    six_size=lambda x:(sum(x[:6])/6+sum(x[6:]))/6
    grouped_losses=six_size(wide)
    grouped_wins=six_size(wide[::-1])
    assert grouped_wins<0<grouped_losses
    possible={i:[] for i in range(1,12)}
    for sizes in partitions(11):
        g=len(sizes)
        w=[F(1,g*k) for k in sizes for _ in range(k)]
        assert w==sorted(w) and sum(w)==1
        if 1<g<11:
            assert sum(a*b for a,b in zip(w,wide[::-1]))<0<sum(a*b for a,b in zip(w,wide))
        for order in (wide,wide[::-1]):
            possible[g].append(sum(a*b for a,b in zip(w,order)))
    assert sum(map(len,possible.values()))==112
    assert all(min(possible[k])<0<max(possible[k]) for k in range(2,11))
    return dict(same_multiplicity_bound=(grouped_wins,grouped_losses),
                arbitrary_group_counts={k:(min(v),max(v)) for k,v in possible.items()})


def display_example():
    # The five decimal figures and the three decimal mean were supplied as
    # rounded aggregate percentages. These fixtures do not assert exact prices.
    from itertools import product
    a=F("0.539")
    e=F("-0.58807")
    m=F("-1.09711")
    center=amounts(a,e,m)
    groups=identity_example(a,e,m)
    vals=[]
    for da,de,dm in product([-1,1],repeat=3):
        mean=a+da*F("0.0005")
        ex=e+de*F("0.000005")
        mid=m+dm*F("0.000005")
        v=amounts(mean,ex,mid)
        identity_example(mean,ex,mid)
        vals.append(v)
    limits={k:(min(row[k]for row in vals),max(row[k]for row in vals))
            for k in center if isinstance(center[k],F)}
    assert limits["linear_after_cost_micro"][1]<0
    return dict(center=center,nearest_rounding_bounds=limits,weighting_sensitivity=groups)


if __name__=="__main__":
    print(json.dumps(display_example(),default=lambda q:round(float(q),10),sort_keys=True))
