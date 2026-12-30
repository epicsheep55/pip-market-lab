"""Conditional upper limits only. No account state, actual costs or eligibility."""
from fractions import Fraction as F
from hashlib import sha256
from math import ceil,floor
from pathlib import Path
from runpy import run_path

_prior=Path(__file__).resolve().parent.parent/'next/row.py'
if sha256(_prior.read_bytes()).hexdigest()!='d0b376c4df3c8c66daace372b51030ecaea61420f1ea68f979d0107143b481d4':
    raise ValueError('Prior synthetic source changed')
PRIOR=run_path(str(_prior))
MODEL=PRIOR['MODEL']
MAX_RENT=PRIOR['MAX_RENT']
FEE=PRIOR['FEE']


def _clip(n):
    return None if n<0 else min(n,MAX_RENT)


def _one(unit,paid,gross,mark,buy,sale):
    # All costs expressed in lamports before rounding. Stop is strict,
    # so the largest integer below its threshold is ceil(threshold)-1.
    cap=floor((620000-paid)/unit)-buy
    upper=ceil(((mark-unit*sale)*F(20,17)-paid)/unit)-buy-1
    recovery=gross-(buy+sale)*unit >= F(19,20)*paid
    cash=floor((gross-paid)/unit)-buy-sale
    guard=min(cap,upper) if recovery else -1
    return dict(guard_max=_clip(guard),cash_max=_clip(cash),
                combined_max=_clip(min(guard,cash)),recovery=recovery)


def intervals(sol,rate,back,worst):
    """Return inclusive lamport limits for one conditional monetary comparison."""
    u,r=PRIOR['_rates'](sol,rate)
    PRIOR['_uint'](back,1)
    if type(worst) is not int or worst<1:
        raise ValueError('Positive integer lot mark required')
    credit=min(r,F(1))
    paid=500000*max(r,F(1))
    gross=back*credit
    mark=min(F(worst),485000*credit,gross)
    result={k:_one(u,paid,gross,mark,b,s) for k,b,s in (
            ('zero',0,0),('best_policy',1,FEE),('ceiling',FEE,FEE))}
    if result['zero']['guard_max'] is None:
        condition='impossible_even_free'
    elif result['best_policy']['guard_max'] is None:
        condition='impossible_with_sale_reserve'
    elif result['ceiling']['guard_max'] is None:
        condition='depends_on_entry_fee'
    elif result['ceiling']['guard_max']==MAX_RENT:
        condition='within_modeled_range'
    else:
        condition='depends_on_setup'
    return dict(condition=condition,**result)


def example(buy_out,spot,back,rate):
    """Construct a fictional 75 bp comparison, never a receipt."""
    lot=MODEL['minimum'](buy_out,75)
    quoted=1+(back-1)*400//397
    pair=dict(size=500000,bps=75,buy_out=buy_out,buy_min=lot,sell_in=lot,
              sell_out=quoted,sell_min=back)
    return dict(synthetic=True,checked=True,sol='60',rate=rate,review_rate=rate,
                gas=20000,spot=spot,pair=pair)


def fixture():
    return example(125,4096,517375,'1.005')


def assess(row):
    """Only the monetary portion of a stipulated fresh synthetic pair.

    Upstream market, risk, freshness, venue and identity checks remain external.
    Missing facts never turn into account observations or trade permission.
    """
    unknown=dict(status='withheld',actual_fee=None,setup=None,actual_profit=None,
                 eligibility=None,verified_trades=0,live_authority=False,
                 reference=None,intervals=None)
    if (type(row) is not dict or row.keys()!=fixture().keys()
            or row['synthetic'] is not True or row['checked'] is not True):
        return unknown
    pair=row['pair']
    if type(pair) is not dict or pair.get('size')!=500000:
        return unknown
    try:
        spot=PRIOR['_uint'](row['spot'],1)
        ref=MODEL['paired'](pair,row['gas'],row['rate'],row['review_rate'],spot)
        limits=intervals(row['sol'],row['rate'],pair['sell_min'],spot*pair['buy_min'])
    except (TypeError,KeyError,ValueError,ArithmeticError):
        return unknown
    status=('reference_block' if not ref['meets'] else
            'guard_block' if limits['best_policy']['guard_max'] is None else
            'fee_unresolved' if limits['ceiling']['guard_max'] is None else 'conditional')
    return dict(unknown,status=status,reference=ref,intervals=limits)
