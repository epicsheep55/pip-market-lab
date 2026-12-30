"""Aggregate ticket arithmetic with invented, deterministic price ladders only."""
from fractions import Fraction as F
from math import floor

CAP=820000
ROWS=((14,500000,420000),(48,750000,620000),(7,820000,820000))


def ladder(limit, first_units, lots, bid=F(49,50)):
    # First tier costs one micro per atom. Additional lots have exact costs.
    atoms_per_lot,micros_per_lot=lots
    assert limit>=first_units and atoms_per_lot<micros_per_lot
    k,r=divmod(limit-first_units,micros_per_lot)
    assert not r
    atoms=first_units+k*atoms_per_lot
    proceeds=bid*atoms
    assert proceeds.denominator==1
    return atoms,int(proceeds)


def ambiguity(big, small, old_atoms):
    markup=big-old_atoms
    a=(old_atoms-4*markup,(4,5))
    b=(old_atoms-5*(markup//3),(5,8))
    old_a=ladder(big,*a)
    old_b=ladder(big,*b)
    new_a=ladder(small,*a)
    new_b=ladder(small,*b)
    assert old_a==old_b and old_a[0]==old_atoms
    assert new_a!=new_b
    assert new_a[1]*100<95*small<new_b[1]*100
    # Same hypothetical threshold even after two fixed benchmark charges.
    assert (new_a[1]-6129)*100<95*small<(new_b[1]-6129)*100
    return dict(both_large=old_a, smaller_a=new_a, smaller_b=new_b)


def fee_limits(numerical_fee):
    assert numerical_fee>=0
    matched=sum(c for c,u,v in ROWS if u==v)
    fit=sum(c for c,u,v in ROWS if u==v and v+numerical_fee<=CAP)
    return dict(entry_floor=floor(CAP-numerical_fee),present_same_size=matched,
                unchanged_under_cap=fit)


def run():
    assert sum(c for c,_,_ in ROWS)==69
    assert sum(c for c,u,v in ROWS if u!=v)==62
    assert fee_limits(F(1,10**8))["unchanged_under_cap"]==0
    assert fee_limits(0)["unchanged_under_cap"]==7
    rates=[F(3100), F(6129,2), F(6129,2)+F(1521825*6129,100000)]
    boundaries=[fee_limits(f)for f in rates]
    assert [r["entry_floor"]for r in boundaries]==[816900,816935,723662]
    results=[ambiguity(500000,420000,470000),ambiguity(750000,620000,690000)]
    return dict(entry_ceiling_cases=boundaries,synthetic_price_ladders=results)


if __name__=="__main__":
    print(run())
