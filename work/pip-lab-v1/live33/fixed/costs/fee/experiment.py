"""Frozen synthetic contrasts. All votes and planning outcomes use the staged code."""
from dataclasses import replace
from decimal import Decimal, localcontext
from fractions import Fraction as F
from math import floor
from pathlib import Path
from runpy import run_path

ST = run_path(str(Path(__file__).with_name('stage.py')))
MINIMUM = run_path(str(Path(__file__).resolve().parent.parent / 'model.py'))['minimum']


def minimum(out):
    return MINIMUM(out, 74)


def first_out(amount):
    """First output giving at least amount after rounding up the 74 bp minimum."""
    out = (amount - 1) * 10000 // 9926 + 1
    assert minimum(out-1) == amount-1 and minimum(out) == amount
    return out


def thresholds(p, gas):
    need = (95*p + 99)//100 + 2*gas
    cap = minimum(p*103//100)*103//100
    return dict(need=need, sell_out=first_out(need), cap_out=cap, fits=minimum(cap) >= need)


def two_legs(buy, sale):
    tokens = minimum(buy)
    return dict(buy_out=buy, buy_min=tokens, sell_in=tokens, sell_out=sale, sell_min=minimum(sale))


def shape_pair(p, shape):
    method = {'mark': lambda n: n, 'flat': first_out, 'better': lambda n: n*1025//1000}[shape]
    out = method(p)
    return two_legs(out, method(minimum(out)))


def micro(value):
    raw = F(str(value))*1000000
    assert raw.denominator == 1
    return int(raw)


def estimate_limit(ctx):
    """The preliminary estimate's maximum per-leg gas, confirmed by its own predicate."""
    plan = ctx.plan
    p = micro(plan.amount)
    f = F(str(plan.fee_pct))/100
    s = F(str(plan.slippage_pct))/100
    factor = ((1-f)*(1-s))**2
    last = floor(p*(factor - F(95,100))/(1 + factor))
    terms = dict(min_entry=ctx.limits.min_entry, max_entry=ctx.limits.max_entry)
    for amount, expected in ((last, True), (last+1, False)):
        altered = replace(plan, gas_usd=amount/1000000)
        assert ST['estimated_round_trip_ok'](altered, **terms) is expected
    # The marked branch rounds each gas allowance upward to a whole $0.0001.
    quantum = last//100*100
    token = ctx.token
    for price, gas, expected in ((quantum/50, quantum, True),
                                 (quantum/50+0.01, quantum+100, False)):
        view = dict(ST['base']['reference']('8.00'), equity=ctx.equity, cash=ctx.cash,
                    reference_only=False, sol_price=price)
        altered, _ = ST['plan_and_limits'](token, view)
        assert replace(plan, gas_usd=gas/1000000) == altered
        assert ST['estimated_round_trip_ok'](altered, **terms) is expected
    return dict(max_gas=last, max_rounded_gas=quantum, max_sol_usd=quantum//50)


def contexts():
    for frame in ('eight', 'reference'):
        for depth, bumped in ((30000,False), (50000,False), (100000,False), (100000,True)):
            yield frame, depth, bumped, *ST['profile'](frame, depth, bumped)


def rows():
    output = []
    for frame, depth, bumped, ctx, alternative in contexts():
        p = micro(ctx.plan.amount)
        limit = estimate_limit(ctx)
        for shape in ('mark','flat','better'):
            pair = shape_pair(p,shape)
            quoted = ST['project'](ctx.token,p,pair)
            case = replace(ctx,token=quoted)
            ref = ST['vote'](case)
            alt = ST['vote'](replace(case, plan=alternative))
            assert ST['vote'](replace(case, plan=alternative, reference_only=False)) == alt
            assert ST['vote'](replace(case, reference_only=False)) == ref
            for value, plan in ((ref,ctx.plan),(alt,alternative)):
                g = value['gas']
                assert value['estimate'] == (g <= limit['max_gas'])
                assert value['risk'] == (pair['sell_min'] >= thresholds(p,g)['need'])
                f, s = (F(str(x))/100 for x in (plan.fee_pct,plan.slippage_pct))
                revenue = (p-g) * ((1-f)*(1-s))**2 - g
                exact = 100*(p-revenue)/p
                assert value['estimate'] == (0 <= exact <= 5)
                observed = Decimal(value['estimate_loss_pct'])
                with localcontext(prec=60):
                    assert observed == Decimal(exact.numerator)/Decimal(exact.denominator)
                initial = exact - F(observed)
                expected = {600000:1,750000:-1}.get(p,0) if g == 20000 else 0
                assert initial == F(expected,3*10**59)
            assert alt['net'] - ref['net'] == 2*(ref['gas'] - alt['gas'])
            output.append(dict(frame=frame, depth=depth, p=p, bumped=bumped, shape=shape,
                               pair=pair, reference=ref, ceiling=alt, estimate_limit=limit,
                               slip_pct=str(ctx.plan.slippage_pct), fee_pct=str(ctx.plan.fee_pct)))
    return output


def boundary():
    """Check every feasible dollar-mark edge with actual staged knees at minus one raw unit."""
    seen, results = set(), []
    for frame, depth, bumped, ctx, _ in contexts():
        p, g = micro(ctx.plan.amount), micro(ctx.plan.gas_usd)
        if (p,g) in seen:
            continue
        seen.add((p,g))
        t = thresholds(p,g)
        alt = dict(p=p, ref_gas=g, need=t['need'], peak=minimum(t['cap_out']),
                   fits=t['fits'], optimistic_upper=minimum(p*103*103//10000))
        # Maximal purchase followed by maximal sale at a common $1 token mark.
        top = two_legs(p*103//100,t['cap_out'])
        c = ST['project'](ctx.token,p,top)
        assert ST['vote'](replace(ctx,token=c))['risk'] == t['fits']
        if t['fits']:
            # 800000 needs a flat return, so its buy quote must stay below the peak.
            buy = first_out(p) if t['need'] <= p else p*103//100
            for delta in (0,-1):
                pair = two_legs(buy,t['sell_out']+delta)
                token = ST['project'](ctx.token,p,pair)
                vote = ST['vote'](replace(ctx,token=token))
                assert vote['gate_delta'] == delta and vote['risk'] == (delta == 0)
            alt['first_sale_out'] = t['sell_out']
        results.append(alt)
    assert len(results) == 7
    return results


def rounding():
    """The same 40-cent threshold can pass at a coarser value per raw unit."""
    samples = []
    for price, decimals, units in ((.412,2,100),(1.03,2,40)):
        ctx, _ = ST['profile']('eight',30000,False,spot=price,decimals=decimals)
        assert micro(ctx.plan.amount) == 400000 and micro(ctx.plan.gas_usd) == 20000
        for delta in (0,-1):
            pair = two_legs(units,423131+delta)
            quoted = ST['project'](ctx.token,400000,pair)
            result = ST['vote'](replace(ctx,token=quoted))
            assert pair['buy_min'] == units and result['risk'] is (delta==0)
            assert result['gate_delta'] == delta and not result['estimate']
            samples.append(dict(token_usd=str(price),decimals=decimals,pair=pair,risk=result['risk']))
    return samples


def bump_control():
    """Hold depth and quote fixed, cross only the calm-volatility threshold."""
    calm, _ = ST['profile']('reference',30000,False)
    high, _ = ST['profile']('reference',30000,True)
    assert replace(calm.token, volatility_pct=13.) == high.token
    assert replace(calm.plan,gas_usd=.03) == high.plan
    pair = shape_pair(500000,'better')
    seen = []
    for base in (calm,high):
        token = ST['project'](base.token,500000,pair)
        votes = [ST['vote'](replace(base,token=token,plan=plan))['risk']
                 for plan in (calm.plan,high.plan)]
        assert votes == [True,False]
        seen.append(votes)
    return dict(p=500000,depth=30000,minimum=pair['sell_min'],ranges_pct=[5,13],
                columns_gas=[20000,30000],risk=seen)


def controls():
    """Favorable economics cannot rescue missing evidence or changed risk inputs."""
    ctx, alt = ST['profile']('reference',30000,False)
    pair = shape_pair(500000,'better')
    q = ST['project'](ctx.token,500000,pair)
    assert ST['vote'](replace(ctx,token=q))['risk']
    n = 0
    for plan in (ctx.plan,alt):
        for changed in (dict(quote_full=False),dict(entry_quote_raw=600000),
                        dict(return_quote_raw=None),dict(quote_at=930),
                        dict(exit_quote_at=1006),dict(quote_at=986,exit_quote_at=999),
                        dict(quote_pool='other'),dict(impact_pct=1.00001),
                        dict(volatility_pct=20),dict(macro_at=None),dict(migration_verified=False)):
            vote = ST['invoke'](ST['macro_chief'](replace(ctx,plan=plan,token=replace(q,**changed))))
            assert vote['vote'] == 'NO'
            n += 1
    for change in (dict(buy_min=0),dict(sell_in=1),dict(sell_min=pair['sell_out']),
                   dict(buy_out=1),dict(sell_out=2**64)):
        try:
            ST['project'](ctx.token,500000,dict(pair,**change))
        except (AssertionError,ST['Unavailable']):
            n += 1
        else:
            raise AssertionError('Bad quantity retained')
    return n
