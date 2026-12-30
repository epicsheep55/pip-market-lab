"""Research-only 50-cent network and deposit comparison. Prepared numerical inputs only."""
from decimal import Decimal as D, ROUND_CEILING, localcontext

FIXED={'fixed_2c':D('.02'),'fixed_3c':D('.03')}
MODES=(*FIXED,'cap_50k')
RENT_CAP=5_000_000
PRINCIPAL=500_000
FEE_CAP=50_000
SOL=D(1_000_000_000)
USDC=D(1_000_000)
ZERO=D(0)
CLOCK_FIELDS={'source','sol','usdc','received','server','age'}
PAIR_FIELDS={'complete','entry_raw','returned','entry_at','exit_at','rate'}


def money(v,lo,hi):
    return type(v) is D and v.is_finite() and D(lo)<=v<=D(hi)


def integer(v,minimum=0,maximum=2**64-1):
    return type(v) is int and minimum<=v<=maximum


def scenario(price,mode,rent,returned=500000,rate=D(1)):
    """Synthetic par and frictionless-route defaults. The monitor requires explicit source evidence."""
    if not (type(mode) is str and mode in MODES
            and (price is None or money(price,'.01','100000'))
            and (rent is None or integer(rent,0,RENT_CAP))
            and (returned is None or integer(returned,1))
            and money(rate,'.995','1.005')):
        raise ValueError('Invalid normalized scenario')
    with localcontext() as ctx:
        ctx.prec=96+sum(len(x.as_tuple().digits) for x in (price,rate) if x is not None)
        debit=D(PRINCIPAL)/USDC*max(D(1),rate)
        gross=None if returned is None else D(returned)/USDC*min(D(1),rate)
        leg=FIXED.get(mode)
        if mode=='cap_50k' and price is not None:
            leg=(D(FEE_CAP)/SOL*price).quantize(D('.0001'),rounding=ROUND_CEILING)
        fees=None if leg is None else 2*leg
        setup=ZERO if rent==0 else None
        if rent is not None and price is not None:
            setup=D(rent)/SOL*price
        after_fees=initial=prefund=after_setup=loss=paid=recovered=None
        if fees is not None:
            if setup is not None:
                initial=debit+leg+setup
                prefund=initial+leg
            if gross is not None:
                after_fees=gross-fees
                loss=debit-after_fees
                if setup is not None:
                    after_setup=after_fees-setup
                    paid=debit-after_setup
                    recovered=paid-setup
        return dict(debit=debit,gross=gross,leg=leg,fees=fees,after_fees=after_fees,
                    rent_usd=setup,initial=initial,prefund=prefund,after_setup=after_setup,
                    loss_before_rent=loss,loss_now=paid,loss_if_recovered=recovered)


def valid_mark(now,m):
    if not (integer(now,1) and type(m) is dict and m.keys()==CLOCK_FIELDS
            and type(m['source']) is str and m['source']=='Kraken'
            and money(m['sol'],'.01','100000') and money(m['usdc'],'.995','1.005')
            and integer(m['received'],1,now) and integer(m['server'],1)
            and integer(m['age'],0,30)):
        return False
    # Never reset the response clock at display time.
    return (-5<=m['received']-m['server']<=30
            and max(now-m['server'],m['age']+now-m['received'])<=30)


def simultaneous(now,p,m):
    return (type(p) is dict and p.keys()==PAIR_FIELDS and p['complete'] is True
            and integer(p['entry_raw'],PRINCIPAL,PRINCIPAL) and integer(p['returned'],1)
            and money(p['rate'],'.995','1.005') and p['rate']==m['usdc']
            and integer(p['entry_at'],m['received'],now)
            and integer(p['exit_at'],p['entry_at'],now)
            and p['exit_at']-p['entry_at']<=12 and now-p['entry_at']<=60)


def shadow(now,pair=None,mark=None,deposit=None):
    """The caller has tied both minima to one exact route. Only numerical research output.

    A deposit is a hypothetical newly paid setup total, never inferred from a wallet.
    """
    ok=valid_mark(now,mark)
    paired=ok and simultaneous(now,pair,mark)
    price=mark['sol'] if ok else None
    rent=deposit if integer(deposit,0,RENT_CAP) else None
    minimum=pair['returned'] if paired else None
    rate=mark['usdc'] if ok else D(1)
    options={}
    for mode in MODES:
        option=scenario(price,mode,rent,minimum,rate)
        if not paired:
            for k in ('debit','initial','prefund'):
                option[k]=None
        options[mode]=option
    interval=None
    if paired:
        low=scenario(price,'cap_50k',0,minimum,rate)
        high=scenario(price,'cap_50k',RENT_CAP,minimum,rate)
        interval=dict(no_setup=low['loss_now'],maximum_setup=high['loss_now'])
    return dict(mark=ok,pair=paired,estimates=options,conditional_cap_loss_usd=interval,
                assumed_setup_lamports=rent,actual_fee=None,actual_rent=None,
                actual_recovery=None,observed_fee_at=None,live=False)
