"""Synthetic PIP-464 endpoint. No market access. Entries are admitted groups, not a clock log."""
from decimal import Decimal, localcontext, MAX_EMAX, MIN_EMIN, Inexact

BLOCK = 13*7*24
END = 4*BLOCK
SYMBOLS = frozenset(('BNB','BTC','ETH','SOL','TAO','XRP','ZEC'))
ARMS = frozenset((f,m) for f in ('kucoin','binance') for m in (0,200))
FIELDS = frozenset(('d','symbol','hours','feed','micro','status','net'))


def _total(values):
    """Return the exact sum despite low caller precision or near-cancellation."""
    nonzero = [v for v in values if not v.is_zero()]
    if not nonzero:
        return Decimal(0)
    with localcontext() as ctx:
        ctx.Emax,ctx.Emin,ctx.clamp = MAX_EMAX,MIN_EMIN,0
        ctx.prec = (max(v.adjusted() for v in nonzero) -
                    min(v.as_tuple().exponent for v in nonzero) +
                    1 + len(str(len(nonzero))))
        ctx.traps[Inexact] = True
        return sum(nonzero,Decimal(0))


def check(rows):
    """Return (passed, four Decimal floors, four all-sold counts), or raise ValueError.

    Report unadjusted floors while requiring each block to survive zeroing its
    single largest positive contribution. Only the full upstream timeline
    can rule out completely missing groups or show why an intent was admitted.
    """
    groups = {}
    try:
        stream = iter(rows)
    except TypeError as exc:
        raise ValueError('expected an iterable of dicts') from exc
    for num,row in enumerate(stream,1):
        if not isinstance(row,dict) or row.keys()!=FIELDS:
            raise ValueError(f'row {num}: wrong fields')
        d,s,h,f,m,state,net = (row[k] for k in ('d','symbol','hours','feed','micro','status','net'))
        if type(d) is not int or d<0 or d>=END or d%6:
            raise ValueError(f'row {num}: decision clock')
        if type(s) is not str or s not in SYMBOLS:
            raise ValueError(f'row {num}: symbol')
        if type(h) is not int or h not in (24,72) or d+1+h>=END:
            raise ValueError(f'row {num}: hold or cutoff')
        if type(f) is not str or type(m) is not int or (f,m) not in ARMS:
            raise ValueError(f'row {num}: venue or charge')
        if type(state) is not str or state not in ('sold','open_refusal'):
            raise ValueError(f'row {num}: unsettled or unknown status')
        if type(net) is not Decimal or not net.is_finite():
            raise ValueError(f'row {num}: finite Decimal net required')
        if state=='open_refusal' and not net.is_zero():
            raise ValueError(f'row {num}: opening refusal has a nonzero result')
        symbol,hold,legs = groups.setdefault(d,(s,h,{}))
        if (symbol,hold)!=(s,h):
            raise ValueError(f'decision {d}: inconsistent symbol or hold')
        if (f,m) in legs:
            raise ValueError(f'decision {d}: duplicate venue and charge')
        legs[f,m] = (state,net)

    contributions = [[] for _ in range(4)]
    counts = [0]*4
    reserved_through = -1
    for d in sorted(groups):
        _,h,legs = groups[d]
        if legs.keys()!=ARMS:
            raise ValueError(f'decision {d}: missing venue or charge')
        if d<=reserved_through:
            raise ValueError(f'decision {d}: previous planned holding period still reserved')
        reserved_through = d+1+h
        b = d//BLOCK
        contributions[b].append(min(net for _,net in legs.values()))
        counts[b] += int(all(state=='sold' for state,_ in legs.values()))
    floors = tuple(_total(v) for v in contributions)
    largest = tuple(max([Decimal(0),*v]) for v in contributions)
    protected = tuple(_total([floor,peak.copy_negate()])
                      for floor,peak in zip(floors,largest,strict=True))
    passed = all(floor>0 and remainder>0 and n>=25
                 for floor,remainder,n in zip(floors,protected,counts,strict=True))
    return passed,floors,tuple(counts)
