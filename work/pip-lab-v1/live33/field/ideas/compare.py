"""One paper-only comparison. Inputs are verified normalized evidence, never trade instructions."""
from decimal import Decimal as D, localcontext
from hashlib import sha256
from pathlib import Path
import runpy

ARITH=Path(__file__).resolve().parents[2]/'cost_shadow'/'estimate.py'
assert sha256(ARITH.read_bytes()).hexdigest()=='36b5fa232624465f88a679fa358bd9fda7162b7724c98f5e19a30f571dc9cb31'
COST=runpy.run_path(str(ARITH))


def compare(returned,rate,mode,low,high):
    if not (type(mode) is str and mode in COST['FIXED']
            and COST['integer'](returned,1)
            and COST['money'](rate,'.995','1.005')
            and COST['money'](low,'.01','100000')
            and COST['money'](high,'.01','100000') and low<=high):
        raise ValueError('invalid comparison')
    def margin(price,choice):
        case=COST['scenario'](price,choice,None,returned,rate)
        return case['after_fees']-D('.95')*case['debit']
    with localcontext() as ctx:
        ctx.prec=96+sum(len(x.as_tuple().digits) for x in (low,high,rate))
        fixed=margin(low,mode)
        cheap=margin(low,'cap_50k')
        dear=margin(high,'cap_50k')
    assert cheap>=dear
    label=('fixed_nonnegative' if fixed>=0 else 'both_caps_short' if cheap<0
           else 'mixed' if dear<0 else 'robust_difference')
    return dict(fixed=fixed,cheap=cheap,dear=dear,outcome=label)
