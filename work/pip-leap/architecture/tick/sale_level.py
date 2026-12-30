"""Illustrative sale target arithmetic. Supports public price evidence only."""
from fractions import Fraction as F
from decimal import Decimal,localcontext,ROUND_HALF_UP
from math import ceil,floor
RETENTION=F(499,500)
EXAMPLE=F(82,100)

def amount(x):
    if type(x) in (int,float,str,Decimal,F):
        q=F(str(x))
        if q>0:return q
    raise ValueError('Expected positive decimal')

def exact(x):
    with localcontext() as ctx:
        ctx.prec=300
        v=format(Decimal(x.numerator)/Decimal(x.denominator),'f')
    if F(v)!=x:raise ValueError('Inexact price increment')
    return v.rstrip('0').rstrip('.') if '.' in v else v

def cash_label(cents):
    if not cents:return '0¢'
    p='+' if cents>0 else '−'
    if abs(cents)<F(1,10000):return '<0.0001¢ '+('gain' if cents>0 else 'loss')
    with localcontext() as ctx:
        ctx.prec=300
        x=abs(Decimal(cents.numerator)/Decimal(cents.denominator))
        text=format(x.quantize(Decimal('.0001'),rounding=ROUND_HALF_UP),'f')
    return p+text+'¢'

def checkprice(ask,later=None,step=None):
    a=amount(ask)
    b=amount(later) if later is not None else None
    t=amount(step) if step is not None else None
    z=dict(flat_or_better=None,positive=None,margin_ticks=None,net_sign=None,
           example_cents=None,example_label=None,issue=None)
    if b is not None:
        gap=RETENTION*b-a
        cents=100*EXAMPLE*gap/a
        z.update(net_sign='flat'if not gap else 'positive'if gap>0 else 'negative',
                 example_cents=float(cents),example_label=cash_label(cents))
    if t is None:
        z['issue']='no_confirmed_tick';return z
    if (a/t).denominator!=1:
        z['issue']='ask_off_grid';return z
    required=a/(RETENTION*t)
    target=ceil(required);positive=floor(required)+1
    z.update(flat_or_better=exact(target*t),positive=exact(positive*t))
    if b is not None:
        tick_count=b/t
        if tick_count.denominator!=1:
            z['issue']='later_off_grid'
        else:
            z['margin_ticks']=int(tick_count)-target
    else:z['issue']='missing_bid'
    return z

def from_observation(r):
    v=r.get('case') or {}
    later=r.get('later') or {}
    return checkprice(r['ask'],later.get('bid'),v.get('step'))
