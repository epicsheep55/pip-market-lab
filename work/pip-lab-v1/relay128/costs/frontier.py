"""PIP-438. Offline bounds, with no price-pair input or transaction output."""
from fractions import Fraction as F
from itertools import product
import json
from math import ceil, floor

TIERS = (500,750,1000)
SIZES = (165,170)
BRIDGES = ('absent','present','new')
FEE = 50_000
LIMIT = 800_000
CHANGES = {'entry':(1,0),'sale':(0,1),'both':(1,1)}


def guard(request,expected):
    """Admit only a sealed arithmetic case. The caller sizes it before this check."""
    fields = dict(capital_cents=(800,),cap_cents=(80,),tier_bps=TIERS,size=SIZES,
                  bridge=BRIDGES,entry_fee=(FEE,),sale_fee=(FEE,),extra=(0,),
                  refund=(0,),principal=(expected,),unit=('micro-USDC',),estimate=(None,))
    if type(request) is not dict or type(expected) is not int or not 0<expected<=LIMIT:
        raise ValueError('Need the exact independently computed principal')
    if request.keys()!=fields.keys() or any(type(k) is not str for k in request):
        raise ValueError('Only complete, closed arithmetic cases are supported')
    for field,choices in fields.items():
        if type(request[field]) is not type(choices[0]) or request[field] not in choices:
            raise ValueError('Unconfirmed '+field)


def limits(p,deposit,sol,usdc,row):
    """Prove the integer neighbors by direct inequalities. No fractional lot."""
    A,B,L = max(F(1),usdc),min(F(1),usdc),sol/1000
    paid = p*A+(deposit+FEE)*L
    high = F(97,100)*p*B
    stop = F(85,100)
    margin = high-FEE*L-stop*paid

    def possible(n):
        cost = n*A+(deposit+FEE)*L
        return n*B>=400000 and cost<=LIMIT and F(97,100)*n*B-FEE*L>stop*cost

    lo,hi = row['minimum'],row['maximum']
    assert lo<=hi and possible(lo) and possible(hi)
    assert not possible(lo-1) and not possible(hi+1)
    assert paid<=LIMIT and possible(p)==(lo<=p<=hi)==(row['required'] is not None)
    row['cost_up_microdollars'] = ceil(paid)
    row['debit_room_lamports'] = floor((LIMIT-paid)/L)
    row['spare_units'] = hi-p
    row['short_units'] = max(0,lo-p)
    row['opening_margin_floor_microdollars'] = floor(margin)

    for key,(x,y) in CHANGES.items():
        # A negative delta quantifies a shortfall. It never supplies funds.
        def ok(n,back=None):
            cost = paid+x*n*L
            fee = (FEE+y*n)*L
            mark = high if back is None else min(back*B,high)
            return (cost<=LIMIT and mark-fee>stop*cost and
                    (back is None or back*B>=(2*FEE+(x+y)*n)*L+F(95,100)*p*A))

        boundary = row[key]
        assert ok(boundary) and not ok(boundary+1)
        back = row['required']
        name = 'at_min_'+key
        row[name] = None
        if back is not None:
            assert ok(0,back) and not ok(0,back-1)
            room95 = floor((back*B-F(95,100)*p*A-2*FEE*L)/((x+y)*L))
            room85 = ceil((min(back*B,high)-FEE*L-stop*paid)/((x*stop+y)*L))-1
            n = min(boundary,room95,room85)
            assert n>=0 and ok(n,back) and not ok(n+1,back)
            row[name] = n
    return paid,margin


def calculate(lab,mods):
    where = lab/'progress50/steps/size'
    raw = {n:mods['impulse']['_pinned']((where/n).read_bytes(),h)
           for n,h in mods['impulse']['PINS'].items()}
    price = raw['Prices.json']
    sol,usdc = [F(price[k]['price']) for k in ('sol','usdc')]
    rents = {r['size']:r['lamports'] for r in raw['Rents.json']['records']}
    old = {(r['tier_bps'],r['size'],r['bridge']):r for r in raw['Conditional.json']['rows']
           if r['capital_cents']==800}
    assert len(old)==12
    rows = []
    for bps,size,bridge in product(TIERS,SIZES,BRIDGES):
        plan = mods['breadth']['tier'](800,bps)
        ref = old[bps,size,int(bridge=='new')]
        both = rents[size]+rents[165]
        p = mods['efficiency']['sized'](plan,both,sol,usdc)
        request = dict(capital_cents=800,cap_cents=80,tier_bps=bps,size=size,bridge=bridge,
                       entry_fee=FEE,sale_fee=FEE,extra=0,refund=0,principal=ref['principal'],
                       unit='micro-USDC',estimate=None)
        guard(request,p)
        d = mods['churn']['reserve'](size,bridge,rents)
        strict = mods['range_room']['minimum'](d,FEE,FEE,sol,usdc)
        bottom = ceil(400000/min(F(1),usdc))
        upper = mods['efficiency']['principal'](80,d,FEE,sol,usdc)
        row = dict(tier_bps=bps,plan_cents=plan,size=size,bridge=bridge,
                   principal=p,reserve=ref['reserve_lamports'],deposit=d,
                   strict_min=strict,minimum=max(strict,bottom),maximum=upper)
        row.update(mods['reversal']['charges'](80,p,d,FEE,FEE,sol,usdc))
        row.update(mods['separation']['cash'](p,d,FEE,FEE,sol,usdc))
        cost,margin = limits(p,d,sol,usdc,row)
        assert F(ref['cost'])*10**6==cost and F(ref['margin'])*10**6==margin
        assert ref['plan_cents']==plan and ref['floor_units']==bottom and ref['rent_lamports']==d
        assert ref['reserve_lamports']==(both if ref['reserve_measured'] else 5_000_000)
        assert ref['recover']==row['recover_locked'] and ref['need95']==row['need95']
        assert ref['required']==row['required'] and ref['possible']==(margin>0)
        rows.append(row)
    for a,b in zip(rows[::3],rows[1::3],strict=True):
        assert dict(a,bridge='present')==b
    return rows
