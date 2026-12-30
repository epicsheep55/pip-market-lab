"""Trace the binding constraint on each prior-close ZEC test without using later observations."""
from decimal import Decimal as D,ROUND_CEILING,ROUND_FLOOR
def check_lot(raw,rule,cap):
    ceil=lambda v:v.to_integral_value(rounding=ROUND_CEILING)
    floor=lambda v:v.to_integral_value(rounding=ROUND_FLOOR)
    p=ceil(raw*D('1.001')/rule.tick)*rule.tick
    q=floor(cap/(rule.step*p*D('1.001')))*rule.step
    minimum=ceil(rule.minimum/rule.step)*rule.step
    debit=minimum*p*D('1.001')
    assert debit>cap if q<minimum else debit<=cap
    stress=floor(p*D('.85')*D('.999')/rule.tick)*rule.tick
    if q<minimum:why='minimum_tokens'
    elif q*p<D('.42'):why='principal_floor'
    elif q>rule.maximum:why='max_tokens'
    elif min(q*p,q*stress)<max(rule.quote_min,rule.min_funds):why='minimum_proceeds'
    elif max(q*p,q*stress)>rule.quote_max:why='maximum_value'
    else:why='fits'
    return dict(ok=why=='fits',explanation=why,adjusted=p,minimum=minimum,affordable=q,debit_at_minimum=debit)
