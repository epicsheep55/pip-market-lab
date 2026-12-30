"""Read-only exact 60-cent arithmetic. No imports from the app and no I/O."""
from decimal import Decimal
from fractions import Fraction as F
from math import ceil, floor
from re import fullmatch

P = 600000
MINIMUM, CAP = 400000, 800000
FEE_PROVISION, FULL = 50000, 5000000
REFERENCE = 20000
LOW, HIGH = F(995,1000), F(1005,1000)


def _mark(value, low, high):
    if type(value) is not str or not fullmatch(r'(0|[1-9][0-9]{0,5})(\.[0-9]{1,80})?',value):
        raise ValueError('Expected exact plain decimal text')
    x = Decimal(value)
    if not low <= x <= high or Decimal(str(float(x))) != x:
        raise ValueError('Out-of-range or changed conversion mark')
    return F(x)


def _usd(rate):
    return _mark(rate,LOW,HIGH)


def _unit(sol):
    return _mark(sol,F(1,100),100000)/1000


def _valid_units(x, high=2**64-1):
    return type(x) is int and 1 <= x <= high


def _room(u,reserve):
    return CAP-(FEE_PROVISION+reserve)*u


def size(sol,rate,reserve):
    """Conditional quantity under the measured-reserve branch only. Never alter a quote."""
    u,r = _unit(sol), _usd(rate)
    if reserve is not None and not _valid_units(reserve,FULL):
        raise ValueError('Reservation must be an integer within the sizing limit')
    floor_units = ceil(MINIMUM/min(1,r))
    high = max(F(1),r)
    target = floor(P/r)
    if floor_units*high > _room(u,FULL):
        return dict(full_gate=False,preliminary=None,refine=False,raw=None,same=False)
    first = min(target, floor(_room(u,FULL)/high))
    refine = first < target
    raw = first if not refine else (None if reserve is None else min(target,floor(_room(u,reserve)/high)))
    return dict(full_gate=True,preliminary=first,refine=refine,raw=raw,same=raw==P)


def window(sol,reserve):
    """Exact USD per USDC interval or None under this hypothetical reservation.

    Every rate above one produces fewer than P, so a match can occur only
    where the debit rate is one. In this branch only the floor gate depends
    on the rate in addition to the nominal target. Bounds precede filtering
    for the rate reader's exact, lossless decimal conversion.
    """
    if not _valid_units(reserve,FULL):
        raise ValueError('A hypothetical reservation is required')
    u = _unit(sol)
    broad = floor(_room(u,FULL))
    limited = floor(_room(u,reserve))
    if broad < MINIMUM or limited < P:
        return None
    low = max(LOW, F(MINIMUM,broad))
    edge = F(P,P+1)
    strict = limited > P and low <= edge
    return dict(lower=str(edge if strict else low),include_lower=not strict,
                upper='1',include_upper=True,cap_binds_at_nominal=limited==P)


def compatible_reserves(sol,rate):
    """Mathematical reservation bounds only, with no estimate of account or setup cost."""
    u,r = _unit(sol), _usd(rate)
    if r > 1 or ceil(MINIMUM/r) > _room(u,FULL):
        return None
    upper = min(FULL, floor((CAP-P)/u) - FEE_PROVISION)
    lower = 1 if floor(P/r)==P else max(1, floor((CAP-P-1)/u) - FEE_PROVISION + 1)
    return (lower,upper) if lower <= upper else None


def thresholds(rate):
    """Integer micro-USDC needed under two fixed two-cent reference charges."""
    r = _usd(rate)
    paid,v = P*max(F(1),r), min(F(1),r)
    return dict(need95=ceil((F(19,20)*paid+2*REFERENCE)/v),restore=ceil((paid+2*REFERENCE)/v))


def _priced(rate,back):
    r = _usd(rate)
    out = thresholds(rate)
    paid = P*max(F(1),r)
    net = back*min(F(1),r)-2*REFERENCE
    return dict(out,usd_per_usdc=rate,nominal_micro_usd=str(P*r),debit_micro_usd=str(paid),
                after_reference_micro_usd=str(net),margin95_micro_usd=str(net-F(19,20)*paid),
                risk_ok=back>=out['need95'],restores=back>=out['restore'])


def audit(amount,buy_min,sell_in,sell_min,usdc_usd,verified,sol_usd=None):
    """A matched indicative pair only. Anonymous raw quantities, lossless decimal marks.

    The caller must independently verify the registration, reader, plan,
    origin, clocks, market identity, quantities, marks and safety. A positive
    reference comparison neither checks those facts nor supports a fill.
    """
    hold=dict(status='hold',mark=None,par=None,quantity=None,actual_fee=None,setup=None,
              eligibility=None,profit=None,verified_trades=0,live_authority=False)
    if (verified is not True or not all(_valid_units(x) for x in (amount,buy_min,sell_in,sell_min))
            or amount!=P or buy_min!=sell_in):
        return hold
    try:
        r=_usd(usdc_usd)
        nominal=floor(P/r)
        quantity=dict(unconstrained_raw=nominal,delta_raw=nominal-P,
                      exact_before_reservation=nominal==P,full_gate=None,preliminary=None,
                      refinement_needed=None,raw_if_reserve_unneeded=None,possible_reservation=None,
                      match=None if r<=1 else False)
        if sol_usd is not None:
            info=size(sol_usd,usdc_usd,None)
            bounds=compatible_reserves(sol_usd,usdc_usd)
            # No account information is accepted on this public interface.
            quantity.update(full_gate=info['full_gate'],preliminary=info['preliminary'],
                            refinement_needed=info['refine'],raw_if_reserve_unneeded=info['raw'],
                            possible_reservation=False if bounds is None else True,
                            match=info['same'] if info['raw'] is not None else
                                  (False if bounds is None else None))
        return dict(hold,status='reference',quantity=quantity,
                    mark=_priced(usdc_usd,sell_min),par=_priced('1',sell_min))
    except (ArithmeticError,ValueError,TypeError):
        return hold
