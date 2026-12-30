"""PIP-62. Pure arithmetic for synthetic quote pairs. No application imports, readers or order methods."""
from dataclasses import dataclass
from fractions import Fraction as F
import math

MILLION=1_000_000
UNSPECIFIED=object()

@dataclass(frozen=True)
class Sample:
    cycle:int
    buy:object
    sell:object
    record:object
    principal:int
    minimum_units:int
    minimum_return:int
    plan_amount:object
    gas:object
    rate:object
    # Fictional placeholders for a five-component market identity.
    market:tuple=('asset_A','pool_A','base_A','exchange_A','program_A')
    bound:tuple=('asset_A','pool_A')
    decimals:int=6
    complete:bool=True
    status:str='verified'
    impact:object=0.4
    # This is only a label. It never enters the computation.
    stored_approval:bool=False

def demand(ok,label):
    if not ok: raise ValueError(label)

def number(value,lower,upper,label):
    demand(type(value) in (float,int) and (type(value) is int or math.isfinite(value)),label)
    n=F(str(value))
    demand(lower<=n<=upper,label)
    return n

def inspect(x):
    demand(isinstance(x,Sample),'missing_review')
    demand(x.complete is True and x.status=='verified','incomplete_quote')
    demand(type(x.market) is tuple and len(x.market)==5 and all(type(s) is str and 0<len(s)<=128 for s in x.market)
           and x.bound==x.market[:2],'market_binding')
    demand(type(x.decimals) is int and 0<=x.decimals<=18,'units')
    demand(type(x.cycle) is int and x.cycle>0,'cycle')
    for raw in (x.principal,x.minimum_units,x.minimum_return):
        demand(type(raw) is int and 0<raw<2**64,'raw_amount')
    demand(number(x.plan_amount,F(1,MILLION),10**20,'plan') * MILLION == x.principal,'plan')
    a,b,c=(number(v,0,10**20,'timestamp') for v in (x.buy,x.sell,x.record))
    demand(a<=b<=c and b-a<=12,'leg_timing')
    demand(c-a<=60 and c-b<=60,'age_at_record')
    impact=number(x.impact,0,100,'impact_input')
    demand(impact<=1,'impact_over_one_percent')
    return a,b,c

def valid_gas(x):
    return number(x.gas,0,F(1,10),'network_estimate')*MILLION

def conversion(x):
    if x.rate is None:
        return F(1),'explicit_par_proxy'
    return number(x.rate,F(995,1000),F(1005,1000),'rate_input'),'rate_bound'

def boundary(target,factor):
    raw=target/factor
    return dict(first_cover=-(-raw.numerator//raw.denominator),
                first_surplus=raw.numerator//raw.denominator+1)

def sign(margin):
    return 'above' if margin>0 else 'equal' if margin==0 else 'below'

def assess(old,new,setup=None,elapsed=None):
    """Use both actual time deltas. Optional [a,b) is defined on anchor-record to later reverse only."""
    base=dict(category=None,issue=None,raw_leftover_minimum=None,extra_units_required=None,
              requests_elapsed=None,after_record_elapsed=None,same_ticket=None,
              presettlement_rate=None,return_rate=None,
              before_setup=None,after_setup=None,minimum_quote_comparison=None,setup_comparison=None,
              required_before_setup=None,required_after_setup=None)
    try:
        a0,b0,c0=inspect(old)
        a1,b1,c1=inspect(new)
        demand(old.market==new.market,'market_changed')
        demand(old.decimals==new.decimals,'units_changed')
        demand(old.cycle<new.cycle and c0<a1,'not_later')
        base.update(same_ticket=old.principal==new.principal,requests_elapsed=b1-a0,after_record_elapsed=b1-c0)
        if elapsed is not None:
            low,high=elapsed
            demand(0<=low<high and low<=b1-c0<high,'outside_elapsed')
        available=old.minimum_units
        requested=new.minimum_units
        if requested>available:
            return base|dict(category='above_original_minimum',extra_units_required=requested-available)
        base.update(category='minimum_match' if requested==available else 'smaller_than_minimum',
                    raw_leftover_minimum=available-requested)
        r0,kind0=conversion(old)
        r1,kind1=conversion(new)
        base.update(presettlement_rate=kind0,return_rate=kind1)
        need=old.principal*max(F(1),r0)+valid_gas(old)+valid_gas(new)
        factor=min(F(1),r1)
        before=new.minimum_return*factor-need
        base.update(before_setup=before,minimum_quote_comparison=sign(before),
                    required_before_setup=boundary(need,factor))
        if setup is not None:
            demand(type(setup) is tuple and len(setup)==2,'setup_estimate')
            d=sum(number(v,0,10**20,'setup_estimate') for v in setup)
            base.update(after_setup=before-d,setup_comparison=sign(before-d),required_after_setup=boundary(need+d,factor))
    except ValueError as error:
        return base|dict(issue=str(error))
    return base

