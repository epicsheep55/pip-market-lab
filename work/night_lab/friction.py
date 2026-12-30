"""Wallet-sized sensitivity analysis. No connection to the wallet or any network."""
from decimal import Decimal as D, localcontext
import simbook


def measure(target, fx, end, rent):
    """Bound post-entry safety even when the token and reverse route are ideal.

    This mirrors the conservative mark and reserve checks. An impossible value
    rules a model case out. A positive margin cannot qualify a route.
    """
    with localcontext(prec=80):
        if type(rent) is not int or not 0<=rent<=simbook.RENT_CAP:
            return None
        if not all(type(fx.get(k)) in (int,float) for k in ('rates_at','sol_usd','usdc_usd')):
            return None
        if not end-30<=fx['rates_at']<=end:return None
        obs=dict(at=end,sol_usd=fx['sol_usd'],usdc_usd=fx['usdc_usd'],rates_at=fx['rates_at'])
        amt=simbook.entry_amount(simbook.new_book(),obs,target,rent)
        if not amt:return None
        u=D(str(fx['sol_usd']))/simbook.SOL
        q=D(str(fx['usdc_usd']))
        amount=D(amt)/simbook.MICRO
        gross=amount*max(q,D(1))
        initial=amount*min(q,D(1))
        fee=simbook.FEE_CAP*u
        lock=rent*u
        # The live exit floor is strict at 85%. For a given account cost the
        # conservative marked asset cannot exceed 97% of the bought principal.
        ceiling=initial*D('.97')-fee
        cushion=ceiling-D('.85')*(gross+fee+lock)
        conservative_gap=100*(1-max((D('.95')*gross+2*fee),
                                     D('.85')*(gross+fee+lock)+fee)/initial)
        return dict(usd=target,principal=float(amount*q),cost=float(gross+lock+fee),
                    locked=float(lock),both_fees=float(2*fee),cushion=float(cushion),
                    within=cushion>0,headroom=float(conservative_gap) if cushion>0 else None,
                    overhead_pct=float(100*(2*fee+lock)/(amount*q)))


def table(d):
    end=min(d['last'],d['cutoff'])
    fx=d.get('rates',{})
    snapshot=d.get('wallet',{})
    # A scanner snapshot can arrive after the last paper mark. Only use its
    # simultaneous public prices while the underlying balance is current.
    if (snapshot.get('connected') is True and type(snapshot.get('as_of')) in (int,float)
            and end-30<=snapshot['as_of']<=end and snapshot['as_of']>fx.get('rates_at',0)
            and type(snapshot.get('sol_price')) in (int,float)
            and type(snapshot.get('usdc_price')) in (int,float)
            and .01<=snapshot['sol_price']<=100000 and .995<=snapshot['usdc_price']<=1.005):
        fx=dict(sol_usd=snapshot['sol_price'],usdc_usd=snapshot['usdc_price'],rates_at=snapshot['as_of'])
    stamp=d.get('rent_observed')
    rents=d.get('rents',{})
    if not stamp or not end-3900<=stamp<=end:return []
    if not all(type(rents.get(k)) is int and rents[k]>0 for k in ('165','170')):return []
    if not rents['165']<=rents['170']<=simbook.RENT_CAP/2:return []
    out=[]
    for n,rent in [('standard',rents['165']),('extended',rents['170']),
                   ('standard_bridge',2*rents['165']),('extended_bridge',rents['165']+rents['170'])]:
        for ticket in (.42,.62,.82):
            row=measure(ticket,fx,end,rent)
            if row:out.append(dict(kind=n,**row))
    return out
