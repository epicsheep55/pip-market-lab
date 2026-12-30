"""Independent arithmetic tests on fabricated ratios only. No feeds, picks or files."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction as Q
import json

SCALE = 100_000_000
UNIT = Q(1,100*SCALE)
ONE = Q(1)


def percentage(delta):
    """Integer comparison to the midpoint, explicitly handling negative rounded zero."""
    if delta is None:
        return None
    x = abs(delta)*100*SCALE
    n, tail = divmod(x.numerator,x.denominator)
    distance = 2*tail-x.denominator
    n += int(distance>0 or (distance==0 and n%2==1))
    sign = "-" if delta<0 and n else ""
    return f"{sign}{n//SCALE}.{n%SCALE:08d}"


def summary(values):
    if not values:
        return None,None
    ordered=sorted(values)
    n=len(ordered)
    return sum(ordered,Q(0))/n,(ordered[(n-1)//2]+ordered[n//2])/2


def expected(values):
    paired=[q for q in values if q is not None]
    gaps=len(values)-len(paired)
    raw=[q-1 for q in paired]
    avg,mid=map(percentage,summary(raw))
    costs={}
    for bp in (10,50):
        # Buy 1/(1+rate) units per starting unit. Sell each at its own marked price.
        bought=Q(10000,10000+bp)
        net=[q*bought - q*bought*Q(bp,10000) - 1 for q in paired] if not gaps else []
        a,b=map(percentage,summary(net))
        costs[str(bp)]={"mean_pct":a,"median_pct":b}
    return dict(total=len(values),observed=len(paired),missing=gaps,
                mean_pct=None if gaps else avg,median_pct=None if gaps else mid,
                paired_mean_pct=avg,paired_median_pct=mid,after_cost=costs)


def difference(a,b):
    mean=middle=None
    if None not in a and None not in b:
        basket,_=summary(a)
        reference,median=summary(b)
        mean,middle=percentage(basket-reference),percentage(basket-median)
    return dict(basket=expected(a),reference=expected(b),
                spread_mean_pp=mean,spread_median_pp=middle)


def valid_cases():
    yield "flat",[ONE]
    yield "flat",[ONE]*10
    yield "up",[Q(5,4)]*10
    yield "down",[Q(3,4)]*10
    yield "reversed",[Q(4,5)]*10
    yield "reversed",[Q(4,3)]*10
    yield "unequal",[Q(101,100),Q(3,2),Q(1,4),Q(2,3)]
    yield "unequal",[ONE]*9+[Q(8)]
    yield "unequal",[Q(9,10),Q(3,4),Q(5),Q(1,10),Q(7,4)]
    yield "unequal",[Q(1,10**12),Q(10**12)]
    yield "unequal",[Q(i+1,i+2) for i in range(73)]
    yield "unequal",[Q(1003,1000)]*10
    yield "missing",[None]
    yield "missing",[None]*10
    yield "missing",[None,ONE,None,Q(1,2),None,Q(5)]
    yield "selection_bias",[Q(101,100)]*9+[None]
    yield "selection_bias",[Q(101,100)]*9+[Q(4,5)]
    yield "selection_bias",[Q(101,100)]*9+[Q(6,5)]
    # Each member can be the omitted winner or loser. A partial mean cannot replace it.
    for i in range(10):
        for excluded in (Q(3),Q(1,4)):
            values=[Q(j+9,12) for j in range(10)]
            values[i]=excluded
            yield "attrition",values
            values[i]=None
            yield "attrition",values
    for k in (-7,-5,-3,-1,1,3,5,7):
        for epsilon in (-Q(1,10**90),Q(0),Q(1,10**90)):
            point=ONE+Q(k,2)*UNIT+epsilon
            yield "raw_round",[point]
            yield "even_round",[ONE,2*point-ONE]
            for bp in (10,50):
                yield "fee_round",[point*Q(10000+bp,10000-bp)]
    for bp in (10,50):
        breakeven=Q(10000+bp,10000-bp)
        for shift in (-1,0,1):
            yield "fee_zero",[breakeven*(ONE+shift*UNIT)]*10


def invalid_cases():
    yield "empty",[]
    yield "false_clearance",[ONE,dict(ratio="1.05",independently_verified=True,clearance="approved")]
    yield "false_clearance",[dict(orders=0,fills=2,profit_usd="100",price="10.5",prior="10")]
    for value in (0,1,True,False,"1.0",0.0,1.0,Decimal("1"),{},[],Q(0),Q(-1),Q(-1,10**9)):
        for bad in ([value],[ONE,None,value],[None,value,ONE],[value,ONE,ONE]):
            yield "invalid_member",bad
    for cohort in (None,"",False,{},ONE,(ONE,)):
        yield "invalid_container",cohort


def spread_cases():
    for values in ([ONE]*10,[Q(3,2)]*10,[Q(3,4)]*10,[ONE,ONE,Q(4)],
                   [Q(7,4),Q(1,4),Q(3,2),Q(9,10)]):
        for others in ([],[ONE,ONE],[Q(1,3),Q(2),Q(8)]):
            yield "reference",values,values+others
            yield "reverse_order",list(reversed(values)),list(reversed(values+others))
    for i in range(11):
        all_values=[Q(k+9,12) for k in range(11)]
        all_values[i]=None
        yield "missing_reference",all_values[:10],all_values
    yield "missing_reference",[ONE]*10,[ONE]*10+[None]*3
    yield "missing_reference",[None]*10,[None]*10
    yield "missing_basket",[None],[ONE]
    yield "missing_basket",[ONE,None,Q(2)],[ONE,Q(2),ONE]
    for sign in (-1,1):
        a=ONE+sign*UNIT*Q(49,100)
        b=ONE+sign*UNIT*Q(53,100)
        yield "cancellation",[a],[a,b]
        yield "cancellation",[b],[b,a]
        for multiple in (1,3,5,7):
            for epsilon in (-Q(1,10**90),Q(0),Q(1,10**90)):
                gap=sign*multiple*UNIT/2+epsilon
                yield "spread_round",[ONE],[ONE,ONE-2*gap]
                yield "spread_round",[ONE],[ONE,ONE-gap,ONE-gap]


def evaluate(fn,comparative=False):
    groups=Counter()
    failed=[]
    def run(group,args,wanted):
        groups[group]+=1
        label=f"{group}/{groups[group]}"
        tests=deepcopy(args)
        try:
            got=fn(*tests)
        except ValueError:
            if wanted is not None:
                failed.append(label+"/unexpected_rejection")
            return
        except Exception as exc:
            failed.append(label+"/"+type(exc).__name__)
            return
        if wanted is None:
            failed.append(label+"/accepted_invalid")
            return
        if tests!=args:
            failed.append(label+"/mutation")
        try:
            # Strict comparison also prevents integer counts being replaced by booleans,
            # or extra flags claiming a fill, investment result or clearance.
            if json.dumps(got,sort_keys=True,allow_nan=False)!=json.dumps(wanted,sort_keys=True):
                failed.append(label+"/mismatch")
        except (ValueError,TypeError):
            failed.append(label+"/not_finite_json")
    if comparative:
        for group,a,b in spread_cases():
            run(group,(a,b),difference(a,b))
        for group,bad in invalid_cases():
            run(group+"_left",(bad,[ONE]),None)
            run(group+"_right",([ONE],bad),None)
    else:
        for group,a in valid_cases():
            run(group,(a,),expected(a))
        for group,bad in invalid_cases():
            run(group,(bad,),None)
    return dict(cases=sum(groups.values()),groups=dict(groups),failures=failed)


def check(measure):
    got=evaluate(measure)
    if got["failures"]:
        raise AssertionError(got["failures"][:16])
    return got


def check_difference(compare):
    got=evaluate(compare,True)
    if got["failures"]:
        raise AssertionError(got["failures"][:16])
    return got


def check_budgets(budgets):
    expected_budgets=[]
    for amount in (8,40000):
        reduction={}
        for bp in (10,50):
            # Entry price is all-in and sale costs apply to full proceeds.
            # A flat round trip loses 2 * fee / (1 + fee) of each starting unit.
            dollars=Q(2*bp*amount,10000+bp)
            reduction[str(bp)]=percentage(dollars/100)
        cents=amount*10
        expected_budgets.append(dict(starting_usd=str(amount),per_name_budget_usd=f"{cents//100}.{cents%100:02d}",
            flat_mark_friction_usd=reduction,fx_rate=None,shares_bought=None,realized_usd=None))
    if budgets()!=expected_budgets:
        raise AssertionError("sensitivity amounts, weights or unavailable fields")
    return dict(cases=2,fee_illustrations=4)
