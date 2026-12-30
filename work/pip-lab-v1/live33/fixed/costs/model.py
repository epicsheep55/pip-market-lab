"""Exact arithmetic for fictional public reference quotes. No client or source imports."""
from fractions import Fraction as F
from math import floor,ceil
from re import fullmatch

SIZES=(500000,750000,820000)


def _size(p):
    if type(p) is not int or p not in SIZES:
        raise ValueError('Unsupported size')


def _terms(size,gas,rate):
    _size(size)
    if type(gas) is not int or not (gas==20000 or (gas==30000 and size==500000)):
        raise ValueError('Unsupported plan estimate')
    if rate is None:          # generic Order only, never substitute on Build
        rate='1'
    if type(rate) is not str or not fullmatch(r'[01](?:\.[0-9]{1,14})?',rate):
        raise ValueError('Expected plain decimal')
    u=F(rate)
    if not F(995,1000)<=u<=F(1005,1000):
        raise ValueError('Out of range')
    return size*max(1,u),min(1,u)


def quote(size,back,gas,rate):
    """Input is the minimum before network charges, not the expected output."""
    if type(back) is not int or not 0<back<2**64:
        raise ValueError('Invalid reverse minimum')
    debit,credit=_terms(size,gas,rate)
    need=ceil((F(95,100)*debit+2*gas)/credit)
    restore=ceil(F(debit+2*gas)/credit)
    return dict(need95=need,restore=restore,meets=back>=need,fees=2*gas)


def capacity(size,gas,rate,deposit):
    """Headroom before extra entry outlay, and a conditional setup comparison."""
    debit,_=_terms(size,gas,rate)
    room=floor(620000-debit-gas)
    if deposit is None:
        return room,(False if room<0 else None)
    if type(deposit) is not int or deposit<0:
        raise ValueError('Invalid setup amount')
    return room,deposit<=room


def minimum(out,bps):
    if type(out) is not int or not 0<out<2**64 or type(bps) is not int or bps not in (74,75):
        raise ValueError('Unsupported example')
    return (out*(10000-bps)+9999)//10000


def upper(size):
    """Same-spot necessary ceiling. The whole entry minimum can equal its output."""
    _size(size)
    return minimum(size*103*103//10000,75)


def examples():
    """Par, token spot $1, six decimals, no claims about provider or ballots."""
    rows={}
    for name,bps,buy_out,sell_out in (
        ('flat_order',74,500000,496300),('flat_build',75,500000,496250),
        ('favorable_build',75,515000,518891)):
        tokens=minimum(buy_out,bps)
        back=minimum(sell_out,bps)
        rows[name]=dict(size=500000,bps=bps,buy_out=buy_out,buy_min=tokens,
                        sell_in=tokens,sell_out=sell_out,sell_min=back)
    return rows


def paired(row,gas,bound_rate,review_rate,spot_micro):
    """Only monetary terms, conditional on separate route and evidence checks.

    spot_micro is USD millionths per token atomic unit. Missing Build rate
    cannot fall back to generic par. The same price is used for both legs.
    """
    if type(row) is not dict or row.keys()!={
            'size','bps','buy_out','buy_min','sell_in','sell_out','sell_min'}:
        raise ValueError('Expected synthetic reference amounts')
    if (any(type(n) is not int or not 0<n<2**64 for n in row.values())
            or row['bps']!=75 or row['buy_min']!=row['sell_in']
            or row['buy_min']!=minimum(row['buy_out'],75)
            or row['sell_min']!=minimum(row['sell_out'],75)
            or type(spot_micro) not in (int,F) or spot_micro<=0
            or bound_rate is None or review_rate is None):
        raise ValueError('Missing or inconsistent Build terms')
    p=row['size']
    _terms(p,gas,bound_rate)
    _terms(p,gas,review_rate)
    r=F(bound_rate)
    if r!=F(review_rate):
        raise ValueError('Bound rate changed')
    if not (97*p*r<=100*row['buy_min']*spot_micro
            and 100*row['buy_out']*spot_micro<=103*p*r
            and 97*row['sell_in']*spot_micro<=100*row['sell_min']*r
            and 100*row['sell_out']*r<=103*row['sell_in']*spot_micro):
        raise ValueError('Outside the common price bands')
    return quote(p,row['sell_min'],gas,bound_rate)
