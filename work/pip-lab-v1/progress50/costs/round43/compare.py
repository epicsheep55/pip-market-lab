"""Conditional arithmetic on the one sanitized pair. No price or order client."""
from decimal import Decimal, localcontext
from fractions import Fraction as F
from math import ceil, floor


def fixed(x):
    """Exact finite decimal in micro-USD or USD. Do not round trip via floats."""
    n = F(x)
    with localcontext(prec=96):
        amount = Decimal(n.numerator) / n.denominator
        assert F(amount) == n
        return format(amount, 'f')


def required(cost, credit):
    """First whole micro-USDC that covers the marked debit."""
    value = ceil(cost/credit)
    assert (value-1)*credit < cost <= value*credit
    return value


def scanner(sol):
    # 50,000 lamports, then round UP to the next $0.0001 on each leg.
    return 100*ceil(F(sol)*50_000/1000/100)


def rate_limits(principal, back, usdc):
    up, down = max(F(1), usdc), min(F(1), usdc)
    room = back*down - F(19,20)*principal*up
    assert room > 0
    highest = 2*floor(room/200)
    assert 2*scanner(highest) <= room < 2*scanner(F(highest)+F(1,10**12))
    out = {}
    for buy in (21_000,50_000):
        price = room*1000/(buy+50_000)
        assert price*(buy+50_000)/1000 == room
        assert (price+F(1,10**12))*(buy+50_000)/1000 > room
        cents = floor(price*100)
        assert F(cents,100) <= price < F(cents+1,100)
        out[str(buy)] = dict(exact_usd_per_sol=str(price), highest_whole_cent=cents)
    return dict(room_micro_usd=fixed(room), rounded_sol_max_usd=highest, prepared=out)


def par(row, sol, modules):
    p,b = row['principal'],row['back']
    room = b-ceil(F(19,20)*p)
    split = room//2
    choices = [
        ('recorded',row['fee'],row['fee']),('calm',20_000,20_000),('zero',0,0),
        ('last_equal',split,split),('first_equal_failure',split+1,split+1),
        ('asymmetric_buy',room-split,split),('asymmetric_sell',split,room-split),
        ('rounded_ceiling_at_saved_sol',scanner(sol),scanner(sol)),
    ]
    cases = {}
    checked = 0
    for name, buy, sell in choices:
        r = modules['efficiency']['calc'](p,b,buy,sell,0)
        checked += modules['critic']['challenge'](p,b,buy,sell,0,r)
        w = modules['range_room']['witnesses'](p,buy,sell,0)
        assert w['minimum']==r['need95'] and w['break_even']==r['recover']
        assert not w['below_minimum_passes'] and w['nearest_passes'] and w['nearest_loss']==1
        assert w['passing_loss_count']==p//20 and r['equal_cap']==row['ceiling']
        cases[name]=dict(buy=buy,sell=sell,net=b-buy-sell,**r,witness=w)
    assert cases['recorded']['need95']==row['threshold'] and cases['recorded']['delta95']<0
    return cases, checked


def funded(p,b,sol,usdc,buy,held):
    # All monetary values remain in micro-USD or whole micro-USDC.
    # u is micro-USD per lamport. Both rate and SOL price are exact fractions.
    u = sol/1000
    up, down = max(F(1),usdc), min(F(1),usdc)
    debit, proceeds = p*up, b*down
    purchase, sale, locked = buy*u, 50_000*u, held*u
    cost = debit+purchase+locked
    fees = purchase+sale
    best = min(p*down*F(97,100),proceeds)-sale
    margin = best-F(85,100)*cost
    need = required(F(19,20)*debit+fees, down)
    cash = required(debit+fees+locked, down)
    released = required(debit+fees, down)
    unchanged = required(p*usdc+fees+locked,usdc)
    assert released<=cash and unchanged<=cash
    assert (b>=need) == (proceeds-fees>=F(19,20)*debit)
    assert (b>=cash) == (proceeds-sale>=cost)
    stop_cost=F(85,100)*cost+sale
    stop_first=floor(stop_cost/down)+1
    assert (stop_first-1)*down <= stop_cost < stop_first*down
    best_possible = p*down*F(97,100) > stop_cost
    assert (margin>0)==(best_possible and b>=stop_first)
    # Use cash conservation to bracket the deposit where the strict stop flips.
    stop_max = ceil(((best/F(85,100))-debit-purchase)/u)-1
    assert (held<=stop_max)==(margin>0)
    result = dict(entry_lamports=buy, sale_lamports=50_000, held_lamports=held,
        debit=fixed(debit), proceeds=fixed(proceeds), cost=fixed(cost),
        net=fixed(proceeds-fees), margin=fixed(margin),
        held_micro_usd=fixed(locked), entry_fee_micro_usd=fixed(purchase),
        sale_fee_micro_usd=fixed(sale), cash_delta_micro_usd=fixed(proceeds-sale-cost),
        gross95=need, cash=cash, released=released, same_rate_cash=unchanged,
        cap62=cost<=620000, cap80=cost<=800000, passes95=b>=need,
        best_opening_possible_at_back=margin>0, any_back_could_clear_stop=best_possible,
        first_gross_for_both_if_mark_allows=max(need,stop_first) if best_possible else None,
        max_deposit_at_back_lamports=stop_max,
        retained_after_entry_lamports=1_000_000+3*50_000,
        first_position_native_floor_before_debit_lamports=1_150_000+buy+held)
    return result


def check_funded(p,b,sol,rate,buy,held,r,independent):
    check = independent(p,b,sol,rate,buy,held)
    for name in ('cost','debit','proceeds','net','margin'):
        assert Decimal(r[name])==check[name], (name,r[name],check[name])
    for name in ('cash','released','gross95'):
        assert type(check[name]) is int and r[name]==check[name],(name,r[name],check[name])
    return 8


def size_examples(sol,rate,holds):
    """Why a 50-cent nominal target does not establish this funded quantity."""
    u=sol/1000
    low,high=400_000,800_000
    down,up=min(rate,F(1)),max(rate,F(1))
    minimum=ceil(low/down)
    assert minimum*up+(5_000_000+50_000)*u<=high
    def units(target,rent):
        ceiling=floor((high-(50_000+rent)*u)/up)
        return min(ceiling,max(minimum,floor(target/rate)))
    return dict(balance_min=low,balance_cap=high,
        nominal50_if_broad_reserve=units(500_000,5_000_000),
        nominal50_measured={name:units(500_000,holds[name]) for name in ('165+bridge','170+bridge')},
        nominal_tiers={str(p):units(p,holds['170+bridge']) for p in (400_000,600_000,800_000)})


def run(steps,modules):
    row = modules['distance']['load'](steps)
    rates = modules['breadth']['load'](steps)
    deposits = modules['separation']['load'](steps)
    p,b=row['principal'],row['back']
    assert p==500_000 and b==482_295 and row['i']==132 and row['veto'] and not row['macro']
    assert set(deposits)=={'none','bridge','165','170','165+bridge','170+bridge'}
    sol = F(rates['sol'])
    cases, checks = par(row,sol,modules)
    groups = {}
    tests = 0
    for name,rate in (('par',Decimal(1)),('archived',rates['usdc'])):
        groups[name]=dict(usdc=str(rate),cutoffs=rate_limits(p,b,F(rate)),
             rounded_gross95=required(F(19,20)*p*max(F(rate),F(1))+2*scanner(sol),min(F(1),F(rate))),
             setups=[])
        for buy in (50_000,21_000):
            for label,held in deposits.items():
                r=funded(p,b,sol,F(rate),buy,held)
                tests+=check_funded(p,b,rates['sol'],rate,buy,held,r,modules['reversal']['thresholds'])
                groups[name]['setups'].append(dict(setup=label,**r))
    assert tests==192 and checks==64
    return dict(reference=cases,independent_par_checks=checks,independent_rate_checks=tests,
        prepared_sensitivity=groups,principal=p,back=b,sol=str(rates['sol']),received=rates['received'],
        example_sizing=size_examples(sol,F(rates['usdc']),deposits),
        preserved=dict(i=row['i'],fee=row['fee'],macro=row['macro'],veto=row['veto'],reason=row['macro_reason']),
        conditional_only=True,verified_fees=0,orders=0,completed_sales=0,live_authority=False)


def controls():
    assert scanner(F(60))==3000 and scanner(F('60.00000000001'))==3100
    assert scanner(F('59.9999999'))==3000
    assert required(F('2.000000000000001'),F(1))==3
    assert required(F('1.998'),F('.999'))==2
    a=funded(420_000,420_000,F(50),F('1.002'),50_000,0)
    b=funded(420_000,420_000,F(50),F('.998'),50_000,0)
    assert a['cash']>a['same_rate_cash'] and b['cash']>b['same_rate_cash']
    assert a['debit']=='420840' and b['debit']=='420000'
    for r,rate in ((a,F('1.002')),(b,F('.998'))):
        h=r['max_deposit_at_back_lamports']
        assert funded(420_000,420_000,F(50),rate,50_000,h)['best_opening_possible_at_back']
        assert not funded(420_000,420_000,F(50),rate,50_000,h+1)['best_opening_possible_at_back']
    return 12
