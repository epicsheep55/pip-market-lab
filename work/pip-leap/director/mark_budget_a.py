"""Conditional ceilings for reported marks, with no order or size recommendation."""
from fractions import Fraction as F
from math import floor
from support_a_check import reconcile

CAP=820000
PRICE=F(6129,100000)  # micro-USD per lamport at the benchmark mark
SIDE=50000
TARGET=767350
BRIDGE=754475
TOTAL=TARGET+BRIDGE
P=723662


def boundary(best_percent, deposit, fee, fixed):
    # Single period. No refund, no additional price impact, all other checks
    # ignored. Holding a smaller principal cannot improve this ceiling.
    max_size=floor(CAP-PRICE*(deposit+fee))
    base=P if fixed else max_size
    assert 0<base<=max_size
    obligations=(deposit+2*fee)*PRICE
    first=base+floor(obligations)+1
    sale=floor(base*(1+best_percent/100))
    assert sale<=base*(1+best_percent/100)<sale+1
    return dict(deposit=deposit,fee_each=fee,reference_principal=base,
                maximum_under_cap_alone=max_size,entry=float(base+(deposit+fee)*PRICE),
                locked_plus_charges=float(obligations),hurdle_pct=float(100*obligations/base),
                first_positive=first, upper_sale_on_best=sale,
                additional_if_short=max(first-sale,0), clears=sale>=first)


def run():
    s=reconcile()
    a=s["aligned"]
    best=a["best"]
    assert 4<best<=F(35,2) and a["votes"]==[6,0,1,4,0]
    cases=[boundary(best,d,SIDE,True) for d in (0,TARGET,TOTAL)]
    waived=boundary(best,TOTAL,0,False)
    assert cases[2]["maximum_under_cap_alone"]==P
    assert (cases[2]["first_positive"],cases[2]["upper_sale_on_best"])==(823064,809124)
    assert cases[2]["additional_if_short"]==13940
    assert waived["maximum_under_cap_alone"]==726727
    assert waived["additional_if_short"]==7449
    # Do not infer a joint distribution from aggregate percentages. Four
    # different feasible vectors show what the unreported middle tail permits.
    counts=[]
    for k in range(1,5):
        positive=[best]+[F(8)]*(k-1)+[F(9,2)]*(4-k)+[F(2)]
        residual=11*a["mean"]-sum(positive)-5*a["median"]
        marks=[residual]+[a["median"]]*5+positive
        assert -100<residual<a["median"]
        assert sum(marks)==11*a["mean"] and max(marks)==best
        assert (sum(marks)-best)==10*a["after_removing_one_best"]
        assert [sum(x>t for x in marks)for t in (0,1,4,F(35,2))]==[5,5,4,0]
        results=[sum(floor(P*(1+x/100))>=case["first_positive"]for x in marks)for case in cases]
        assert results==[5,k,0]
        counts.append(results)
    return dict(synthetic_threshold_counts=counts, reference=cases, relaxed_no_fee_ceiling=waived)


if __name__=="__main__":
    import json
    print(json.dumps(run(),sort_keys=True))
