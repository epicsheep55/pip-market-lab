"""Independent offline feasibility bounds for Depth's frozen single-interval model.

Explicitly released normalized records only. No IO. All fixture data is synthetic.
"""
from fractions import Fraction as F
from dataclasses import dataclass
from math import ceil

Q = 1 << 64
DEN = 1_000_000
P = 723_662
LAM = F(6129, 100_000)  # micro-USDC per lamport
FEES = 100_000
LOCK = 767_350 + 754_475
CAP = 820_000


class Unsupported(ValueError):
    """A mark is unavailable. Never enter it in the mean as zero."""


def need(ok, why):
    if not ok:
        raise Unsupported(why)


def up(x, y):
    return (x + y - 1) // y


def positive(x):
    return type(x) is int and x > 0


def hurdle(deposit):
    if deposit is None:
        return None
    need(type(deposit) is int and deposit >= 0, 'deposit')
    buy = P + (deposit + FEES // 2) * LAM
    locked = P + (deposit + FEES) * LAM
    return dict(entry=buy, fits=buy <= CAP, required=locked, whole=ceil(locked),
                positive=locked.numerator // locked.denominator + 1)


@dataclass(frozen=True)
class Interior:
    """Directed leg. All amounts are atoms. Gaps exclude equality at guards."""
    p: int
    L: int
    fee: int
    lo: int
    hi: int
    usable: int
    zero_in: bool

    def __post_init__(self):
        need(all(positive(v) for v in (self.p,self.L,self.lo,self.hi,self.usable)), 'state')
        need(type(self.zero_in) is bool, 'direction')
        need(type(self.fee) is int and 0 <= self.fee < DEN, 'fee')
        need(self.lo < self.p < self.hi, 'start at or beyond guard')

    @classmethod
    def from_pool(cls, rec, src, dst):
        need(rec.get('ok') is True, 'upstream validation')
        a,b = rec.get('t0'),rec.get('t1')
        need(src != dst and (a,b) in ((src,dst),(dst,src)), 'wrong pool')
        for i,t in enumerate((a,b)):
            need(t in ('USDC','WSOL','RAY','JUP','PYTH'), 'unknown token')
            decimals = rec.get(f'd{i}')
            need(type(decimals) is int and decimals == (9 if t == 'WSOL' else 6), 'decimals')
            need(positive(rec.get(f'usable{i}')), 'vault')
        low,high = rec.get('lower'),rec.get('upper')
        need(positive(low) and positive(high), 'guard')
        return cls(rec.get('sqrt'),rec.get('liquidity'),rec.get('fee'),
                   low + up(low,100_000_000),high - up(high,100_000_000),
                   rec['usable1' if a == src else 'usable0'], a == src)

    def reserves(self):
        x,y = F(self.L*Q,self.p), F(self.L*self.p,Q)
        return (x,y) if self.zero_in else (y,x)

    def max_interval(self):
        """Greatest gross input satisfying the interior tick bound, ignoring vault."""
        p,L = self.p,self.L
        if self.zero_in:
            z = (L*Q*(p-self.lo)-1)//(p*self.lo)
        else:
            z = (L*(self.hi-p)-1)//Q
        return ((z+1)*DEN-1)//(DEN-self.fee)

    def gte(self, target):
        """Minimum input producing at least target atoms, ignoring support.
        None means no finite input would suffice under the rounded price rule.
        """
        need(positive(target), 'target')
        p,L = self.p,self.L
        if self.zero_in:
            bound = p - up(target*Q,L)
            if bound <= 0:
                return None
            net = up(L*Q*(p-bound),p*bound)
        else:
            den = L*Q - target*p
            if den <= 0:
                return None
            bound = up(L*Q*p,den)
            net = up(L*(bound-p),Q)
        return up(net*DEN,DEN-self.fee)

    def preimage(self, target, limit=None):
        """Admissible gross interval with all output used and no vault violation."""
        need(limit is None or positive(limit), 'invalid upper bound')
        limit = min(self.usable,limit) if limit is not None else self.usable
        lower = self.gte(target)
        overflow = self.gte(limit+1)
        upper = self.max_interval()
        if overflow is not None:
            upper = min(upper,overflow-1)
        if lower is None or lower > upper or target > limit:
            return None
        return lower,upper

    def exact(self, gross):
        """Independent search for the largest atom output whose inverse fits."""
        allowed = self.preimage(1)
        need(positive(gross) and allowed is not None and allowed[0]<=gross<=allowed[1],
             'unsupported size')
        lo,hi = 1,self.usable+1
        while hi-lo>1:
            mid = (lo+hi)//2
            g = self.gte(mid)
            if g is not None and g <= gross:
                lo = mid
            else:
                hi = mid
        return lo


def chain_interval(legs,target=1):
    bounds = target,None
    for leg in reversed(legs):
        bounds = leg.preimage(*bounds)
        if bounds is None:
            return None
    return bounds


def value(legs,size):
    """Outputs and upper bounds. No mutation of state or token rescaling."""
    need(positive(size) and len(legs)>0,'input')
    actual = size
    ideal = fee_spot = curve = F(size)
    for leg in legs:
        x,y = leg.reserves()
        ratio = y/x
        rate = F(DEN-leg.fee,DEN)
        actual = leg.exact(actual)
        ideal *= ratio
        curve = y*curve*rate/(x+curve*rate)
        fee_spot *= ratio*rate
        assert 0 < actual <= curve < fee_spot <= ideal
    return actual,curve,fee_spot,ideal


def recovery(legs,target):
    """Check whether the fixed input can cover target from a sequence of legs."""
    interval = chain_interval(legs,target)
    actual,curve,fee_spot,ideal = value(legs,P)
    feasible = interval is not None and interval[0]<=P<=interval[1]
    assert feasible == (actual>=target)
    return dict(atom_output=actual,required=target,covered=feasible,
                rules_out_by_spot=fee_spot<=target,rules_out_by_curve=curve<target,
                gross_interval=interval)


def continuous_envelope(legs,size=P):
    """Frozen, fee-free, full reversal ceiling in whole input atoms."""
    slope = F(1)
    k = F(0)
    for leg in legs:
        x,y = leg.reserves()
        k += slope/x
        slope *= y/x
    return int(F(size)/(1+2*k*size))


def chain(rec, token, via=False, reverse=False):
    """A matched path requires the same two exact pool labels on both sides."""
    need(token in ('JUP','PYTH','RAY'),'token')
    path = [('WSOL-USDC','USDC','WSOL'),(token+'-WSOL','WSOL',token)] if via else [
        (token+'-USDC','USDC',token)]
    if reverse:
        path = [(pool,b,a) for pool,a,b in reversed(path)]
    return tuple(Interior.from_pool(rec.get(pool,{}),a,b) for pool,a,b in path)


def pair(start,end,token,via):
    """Arithmetic on upstream-verified slots. Never infer a fill.
    Clock receipt, exact mint identity and account bindings are attestations.
    """
    out = {'buy':None,'same':None,'later':None,'issues':{},
           'role':'via WSOL' if via else 'direct','token':token}
    try:
        need(start.get('slot') in {f'{i}a' for i in range(1,10)}, 'start label')
        need(positive(start.get('clock')) and positive(start.get('bank')), 'start state')
        enter = chain(start.get('pools',{}),token,via)
        bought = value(enter,P)[0]
        out['buy'] = bought
        out['same_ceiling'] = continuous_envelope(enter)
    except Unsupported as ex:
        out['issues']['buy'] = str(ex)
        return out
    for k,record in [('same',start),('later',end)]:
        try:
            if k=='later':
                need(record.get('slot') == start['slot'][0]+'b','second label')
                need(positive(record.get('bank')) and record['bank']>start['bank'],'bank order')
                need(positive(record.get('clock')) and 900<=record['clock']-start['clock']<=1140,'lag')
            leave = chain(record.get('pools',{}),token,via,True)
            returned = value(leave,bought)[0]
            if k=='same':
                assert returned<=out['same_ceiling']<P
            both = enter+leave
            out[k] = returned
            out[k+'_coverage'] = {
                'no_deposit':recovery(both,hurdle(0)['whole']),
                'benchmark':recovery(both,hurdle(LOCK)['whole'])}
            assert out[k+'_coverage']['benchmark']['atom_output']==returned
        except Unsupported as ex:
            out['issues'][k]=str(ex)
    return out
