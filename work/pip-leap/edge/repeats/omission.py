"""Synthetic-only equal-count omission audit. Returns are percentage points."""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import combinations
from math import comb, lcm, prod
from random import Random
import platform
import sys

TEAMS = tuple("majors networks scaling defi ai infrastructure gaming payments memes".split())
NET = F(998,1000)
CHARGE = F(1,5)
TOL = F(1,10**12)
SEED = 17281
DRAWS = 10000


def mean(values):
    a = tuple(values)
    return sum(a, F(0))/len(a) if a else None


@dataclass(frozen=True)
class Leader:
    base: str
    quote: str
    gross: str | None
    sale_quote: str | None = None

    def net(self):
        if self.gross is None or self.sale_quote not in (None, self.quote):
            return None
        return F(self.gross)*NET-CHARGE


@dataclass(frozen=True)
class Start:
    index: int
    bases: tuple
    prices: tuple  # net returns in category order
    repeat: tuple

    def __post_init__(self):
        if not (1 <= len(self.prices) <= len(TEAMS) and
                len(self.prices) == len(self.bases) == len(self.repeat)):
            raise ValueError('invalid start width')
        if len(set(self.bases)) != len(self.bases):
            raise ValueError('duplicate identity')
        if any(type(s) is not bool for s in self.repeat):
            raise ValueError('nonboolean repeat flag')
        if any(not isinstance(x,F) for x in self.prices):
            raise ValueError('expected rational net returns')

    @property
    def k(self):
        return len(self.prices)

    @property
    def m(self):
        return sum(self.repeat)

    @property
    def original(self):
        return mean(self.prices)

    @property
    def change(self):
        return -sum((x for x,flag in zip(self.prices,self.repeat) if flag),F())/self.k

    @property
    def expectation(self):
        return -self.original*self.m/self.k

    @property
    def variance(self):
        if self.k == 1:
            return F()
        v = mean((x-self.original)**2 for x in self.prices)
        return v*self.m*(self.k-self.m)/(self.k**2*(self.k-1))

    @property
    def mixed(self):
        if self.m in (0,self.k):
            return None
        pairs = tuple(zip(self.prices,self.repeat))
        return mean(x for x,f in pairs if not f)-mean(x for x,f in pairs if f)


def packet_valid(packet):
    if not isinstance(packet,dict) or set(packet)!=set(TEAMS):
        return False
    seen = set()
    for l in packet.values():
        if l is None:
            continue
        if (not isinstance(l,Leader) or not isinstance(l.base,str) or
                not l.base.isascii() or not l.base.isalnum() or l.base.upper()!=l.base
                or l.quote not in ('USDT','USDC') or l.base in seen):
            return False
        seen.add(l.base)
    return True


def score(history, last=60):
    if type(last) is not int or not 9 <= last <= 60:
        raise ValueError('bad fixture cutoff')
    valid = {s:packet_valid(history.get(s)) for s in range(7,last+1)}
    complete, trace = [], []
    for s in range(9,last+1):
        row = {'start':s}
        trace.append(row)
        if not valid[s]:
            row['status']='invalid_current'
            continue
        if not (valid[s-2] and valid[s-1]):
            row['status']='invalid_history'
            continue
        items = [(k,history[s][k]) for k in TEAMS if history[s][k] is not None]
        if not items:
            row['status']='checked_empty'
            continue
        repeat, changed, latest_changed, returns = [], [], [], []
        for category, pick in items:
            # Pricing and prior inclusion never affect leadership history.
            prior = [history[j][category] for j in (s-1,s-2)]
            same = [l for l in prior if l is not None and l.base==pick.base]
            repeat.append(bool(same))
            if any(l.quote!=pick.quote for l in same):
                changed.append(pick.base)
            if same and same[0].quote!=pick.quote:
                latest_changed.append(pick.base)
            returns.append(pick.net())
        bases = tuple(l.base for _,l in items)
        row.update(K=len(items),m=sum(repeat),bases=bases,
                   skipped=[b for b,v in zip(bases,repeat) if v],
                   quote_change_any=changed,quote_change_latest=latest_changed)
        if any(x is None for x in returns):
            row['status']='unpriced'
            continue
        c = Start(s,bases,tuple(returns),tuple(repeat))
        row.update(status='priced',original=c.original,skipped_return=c.original+c.change,
                   difference=c.change,expected=c.expectation)
        complete.append(c)
    return complete,trace

def summary(priced):
    effects = [c.change for c in priced]
    repeated = [(name,v,c.k) for c in priced
                for name,v,f in zip(c.bases,c.prices,c.repeat) if f]
    contribution = Counter()
    for name,v,k in repeated:
        contribution[name] += -v/k
    if sum(effects,F()) != sum(contribution.values(),F()):
        raise AssertionError('base reconciliation failed')
    best = max(effects,default=None)
    positive = sum(e>0 for e in effects)
    return {
        'starts':len(priced), 'leaders':sum(c.k for c in priced),
        'distinct_bases':len(set(a for c in priced for a in c.bases)),
        'skipped':len(repeated),'repeated_bases':len(contribution),
        'avoided_losses':sum(v<0 for _,v,_ in repeated),
        'missed_gains':sum(v>0 for _,v,_ in repeated),
        'flat_picks_skipped':sum(v==0 for _,v,_ in repeated),
        'original':mean(c.original for c in priced),
        'cash_skip':mean(c.original+c.change for c in priced),
        'effect':mean(effects),
        'positive_starts':positive,
        'negative_starts':sum(e<0 for e in effects),
        'tie_starts':sum(e==0 for e in effects),
        'mixed_starts':sum(c.m not in (0,c.k) for c in priced),
        'fresh_minus_repeat':mean(c.mixed for c in priced if c.mixed is not None),
        'uniform_expected_effect':mean(c.expectation for c in priced),
        'effect_less_expected':mean(c.change-c.expectation for c in priced),
        'neutralize_base':{a:(sum(effects,F())-v)/len(priced) for a,v in sorted(contribution.items())},
        'best_start_ids':[c.index for c in priced if c.change==best],
        'remove_one_best':(sum(effects,F())-best)/(len(priced)-1) if len(priced)>1 else None
    }


def controls(cases, max_step=200000, max_states=40000):
    """Integer sums on a common lattice keep all paired comparisons exact."""
    starts=sorted(cases,key=lambda c:c.index)
    if len({c.index for c in starts})!=len(starts):
        raise ValueError('duplicate scored start')
    if not starts:
        return {'draws':0,'tail':None,'expectation':None,'exact':None}
    units=lcm(*(v.denominator*c.k for c in starts for v in c.prices))
    divisor=units*len(starts)
    rows=[(range(c.k),c.m,tuple(int(-v*units/c.k) for v in c.prices)) for c in starts]
    target=int(sum((c.change for c in starts),F())*units)
    assert F(target,divisor)==mean(c.change for c in starts)
    tolerance=floor_fraction(TOL*divisor)
    ev=mean(c.expectation for c in starts)
    var=sum((c.variance for c in starts),F())/len(starts)**2
    assignments=prod(comb(c.k,c.m) for c in starts)
    counts=Counter({0:1})
    reason=None
    for ids,m,weights in rows:
        local=Counter(sum(weights[i] for i in mask) for mask in combinations(ids,m))
        if len(counts)*len(local)>max_step:
            reason='exact support step exceeds bound'
            break
        child=Counter()
        for prefix,n in counts.items():
            for step,w in local.items():
                child[prefix+step]+=n*w
        counts=child
        if len(counts)>max_states:
            reason='exact state count exceeds bound'
            break
    exact=None
    if reason is None:
        assert sum(counts.values()) == assignments
        assert F(sum(x*n for x,n in counts.items()),divisor*assignments)==ev
        assert F(sum(x*x*n for x,n in counts.items()),divisor**2*assignments)-ev**2==var
        eq=sum(n for x,n in counts.items() if abs(x-target)<=tolerance)
        better=sum(n for x,n in counts.items() if x>target+tolerance)
        exact={'schedules':assignments,'distinct_sums':len(counts),'tied':eq,
               'better':better,'tail':F(eq+better,assignments)}
    rng=Random(SEED)
    better=tied=total=0
    first=[]
    for draw in range(DRAWS):
        current=0
        trace=[] if draw<3 else None
        for ids,m,weights in rows:
            mask=rng.sample(ids,m)
            if trace is not None:
                trace.append(mask)
            for i in mask:
                current+=weights[i]
        if trace is not None:
            first.append(trace)
        total+=current
        tied+=int(abs(current-target)<=tolerance)
        better+=int(current>target+tolerance)
    return dict(seed=SEED,draws=DRAWS,calls=DRAWS*len(starts),first_masks=first,
                at_least=tied+better,tied=tied,better=better,
                tail=F(tied+better,DRAWS),mean=F(total,DRAWS*divisor),
                expectation=ev,variance=var,exact=exact,exact_limit=reason)


def floor_fraction(x):
    return x.numerator//x.denominator


def report(history,last):
    starts,trace=score(history,last)
    return {
        'python':platform.python_implementation()+' '+platform.python_version(),
        'fixture_end':last,
        'counts':dict(Counter(r['status'] for r in trace)),
        'trace':trace, 'stats':summary(starts),
        'halves':[summary([c for c in starts if a<=c.index<=b]) for a,b in ((9,34),(35,60))],
        'control':controls(starts)
    }
