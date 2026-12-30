"""Offline freshness gate for ONE preassigned public observation. Does no I/O.

Use the frozen input object throughout. The caller validates the returned pair
and retains the first refusal separately. A passing stage confers no authority.
"""
from fractions import Fraction

NS = 1_000_000_000
STEPS = ("entry", "entry_done", "sale", "finish", "review", "publish")


def _require(ok):
    if not ok:
        raise ValueError


def _stamp(t):
    _require(type(t) is tuple and len(t)==2 and all(type(x) is int for x in t))
    _require(0 < t[0] < 253402300800*NS and 0 <= t[1] < 2**64)
    return t


def _wall(x):
    _require(type(x) in (int,float) and 0 < x < 253402300800)
    return Fraction(str(x))*NS


def _span(a,b):
    wall, tick = b[0]-a[0], b[1]-a[1]
    _require(min(wall,tick)>=0)
    return max(wall,tick)


def _remaining(c, proof, base, anchor, stage):
    """Charge the larger elapsed interval at each original evidence checkpoint."""
    headers = []
    for h, ttl in ((proof.mint_clock,30),(proof.price_clock,60)):
        _require(type(h.tick_ns) is int and 0 <= h.tick_ns < 2**64)
        _require(type(h.age) is int and 0 <= h.age <= ttl)
        _require(type(h.date_age) in (float,int) and 0 <= h.date_age <= ttl)
        headers.append(((_wall(h.wall),h.tick_ns), (ttl-Fraction(str(max(h.age,h.date_age))))*NS))
    headers.sort()
    a,b = headers[0][0],headers[1][0]
    tail = _span(anchor,stage)
    second = _span(b,anchor)+tail
    first = _span(a,b)+second
    initial = _span(base,a)+first
    available = min(headers[0][1]-first,headers[1][1]-second)
    for field,ttl in (("audit_at",600),("macro_at",600),("flow_at",120),("sale_at",120),
                      ("observed_at",90),("migration_at",90)):
        start = _wall(getattr(c,field))
        _require(start <= stage[0])
        if field == "observed_at":
            _require(start <= a[0])
        if field in ("audit_at","migration_at"):
            _require(start <= anchor[0])
        # A wall-only source stamp carries no paired tick. Do not erase drift
        # between cycle start and the headers by restarting at tape selection.
        age = base[0]+initial-start
        available = min(available,ttl*NS-age)
    return available, initial


def bind(token, proof, *, cycle, base, anchor, stage, rate, checks):
    """Return a single-use stage checker. Stamps are (wall_ns, monotonic_ns).

    checks supplies pinned market, warning, eligible, priced and reference_usdc
    functions, plus clear(original) for current scope and transient warnings
    and clock() for a second sample after synchronous checks. No history claim.
    """
    index = -1
    try:
        _require(type(cycle) is type(proof.cycle) is int and 0 < cycle < 2**53 and proof.cycle==cycle)
        _require(type(rate) in (float,int) and .995 <= rate <= 1.005)
        _require(token.migration_source=="Solana finalized · PumpSwap")
        _require(type(token.creator) is str and token.creator.strip()
                 and token.creator not in (token.mint,token.pair,token.quote_mint))
        budget,initial = _remaining(token, proof, _stamp(base), _stamp(anchor), _stamp(stage))
        _require(budget>=0 and initial<30*NS)
        prior, used, entry, entry_spent = stage, 0, None, None
        index = 0
    except Exception:
        pass

    def check(step,c,evidence,stamp):
        nonlocal index,prior,used,entry,entry_spent
        check.stamp = None
        i,index = index,-1
        try:
            _require(0<=i<len(STEPS) and type(step) is str and step==STEPS[i])
            _require(c is token and evidence is proof)
            used += _span(prior,_stamp(stamp))
            now, tick = stamp[0]/NS, stamp[1]
            _require(checks.market(c,now) is True and checks.warning(c) is False)
            _require(checks.eligible(c,now) is True and checks.priced(c,rate) is True)
            value = checks.reference_usdc(c,evidence,cycle=cycle,now=now,tick_ns=tick)
            _require(type(value) in (float,int) and value==rate and checks.clear(c) is True)
            final = _stamp(checks.clock())
            used += _span(stamp,final)
            _require(used<=budget and initial+used<30*NS and (i>3 or used<20*NS))
            if i==0:
                entry,entry_spent = final,used
            if i==2:
                _require(min(final[0]-entry[0],final[1]-entry[1])>=2_125_000_000)
            if 1<=i<=3:
                _require(used-entry_spent<=12*NS)
            index,prior,check.stamp = i+1,final,final
            return True
        except Exception:
            return False

    sealed = 0

    def through(step, stamp):
        """Extend one successful review or publication to the shared batch instant."""
        nonlocal index,prior,used,sealed
        check.stamp = None
        i,index = index,-1
        try:
            _require(i in (5,6) and i>sealed and type(step) is str and step==STEPS[i-1])
            used += _span(prior,_stamp(stamp))
            _require(used<=budget and initial+used<30*NS)
            index,sealed,prior,check.stamp = i,i,stamp,stamp
            return True
        except Exception:
            return False

    check.through = through
    check.stamp = None
    return check
