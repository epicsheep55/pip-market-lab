"""Independent synthetic repeat reference. No filesystem, clock, network or trading I/O.

A decision is one tuple in frozen category order. Each cell is either None
(checked, no eligible leader) or one already-certified Pick. A missing or
invalid decision is never interchangeable with a tuple of checked empties.
All price fields are exact positive Fractions. Only the sale may be missing.
"""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction as Q
from itertools import combinations, product
from math import comb, lcm, prod
import random
import re

EMPTY = (None,) * 9
FEE = Q(1, 500)
ZERO = Q(0)
TOL = Q(1, 10**12)
FIRST, LAST = 9, 60


@dataclass(frozen=True)
class Pick:
    base: str
    quote: str
    ask: Q
    sale: Q | None
    certified: bool = True

    @property
    def gross(self):
        return None if self.sale is None else 100 * (self.sale / self.ask - 1)

    @property
    def net(self):
        return None if self.sale is None else 100 * ((1 - FEE) * self.sale / self.ask - 1)


@dataclass(frozen=True)
class Event:
    team: int
    pick: Pick
    prior: tuple  # (scheduled index, quote) for each prior match

    @property
    def repeat(self):
        return bool(self.prior)

    @property
    def changed(self):
        return any(quote != self.pick.quote for _, quote in self.prior)


@dataclass(frozen=True)
class Window:
    start: int
    status: str
    events: tuple = ()
    bad_inputs: tuple = ()


def validate(packet):
    """Return a structural exclusion reason, never an outcome-dependent reason."""
    if packet is None:
        return 'absent'
    if not isinstance(packet, tuple) or len(packet) != 9:
        return 'malformed_decision'
    seen = set()
    for p in packet:
        if p is None:
            continue
        if type(p) is not Pick or p.certified is not True:
            return 'uncertified_cell'
        if type(p.base) is not str or not re.fullmatch('[A-Z0-9]+', p.base):
            return 'identity'
        if type(p.quote) is not str or p.quote not in ('USDT','USDC'):
            return 'identity'
        if p.base in seen:
            return 'duplicate_base'
        if type(p.ask) is not Q or p.ask <= 0:
            return 'invalid_ask'
        seen.add(p.base)
    return None


def transition(raw, through):
    """Classify an elapsed prefix only. No recursive roll-forward of score exclusions."""
    if type(through) is not int or not 8 <= through <= LAST:
        raise ValueError("through must be a scheduled index from 8 through 60")
    if any(type(k) is not int or k < 7 or k > through for k in raw):
        raise ValueError("outside the supplied prefix")
    bad = {s:reason for s in range(7, through + 1) if (reason := validate(raw.get(s)))}
    windows = []
    for s in range(FIRST, through + 1):
        prior = (s-2, s-1)
        defects = tuple((j,bad[j]) for j in (*prior, s) if j in bad)
        if defects:
            status = 'invalid_current' if s in bad else 'invalid_history'
            windows.append(Window(s,status,bad_inputs=defects))
            continue
        events = []
        for team,pick in enumerate(raw[s]):
            if pick is None:
                continue
            matches = tuple((j, earlier.quote) for j in prior
                            if (earlier := raw[j][team]) is not None and earlier.base == pick.base)
            events.append(Event(team, pick, matches))
        if not events:
            status = 'empty'
        elif any(type(e.pick.sale) is not Q or e.pick.sale <= 0 for e in events):
            status = 'unresolved'
        else:
            status = 'complete'
        windows.append(Window(s,status,tuple(events)))
    return tuple(windows)


def mean(xs):
    xs = tuple(xs)
    return sum(xs, ZERO)/len(xs) if xs else None


def inventory(events):
    return dict(leaders=len(events), repeats=sum(e.repeat for e in events),
                changed=sum(e.changed for e in events),
                distinct_bases=len({e.pick.base for e in events}),
                repeated_bases=sorted({e.pick.base for e in events if e.repeat}))


def signs(xs):
    return dict(positive=sum(x > 0 for x in xs), zero=sum(x == 0 for x in xs),
                negative=sum(x < 0 for x in xs))


def priced(window):
    assert window.status == 'complete'
    E = window.events
    K = len(E)
    R = [e for e in E if e.repeat]
    q = Q(len(R),K)
    mu = mean(e.pick.net for e in E)
    fresh = [e.pick.net for e in E if not e.repeat]
    skipped = sum(fresh,ZERO)/K
    delta = skipped - mu
    contrib = {e.pick.base: -e.pick.net/K for e in R}
    if sum(contrib.values(),ZERO) != delta:
        raise AssertionError("contribution identity")
    expected = -q * mu
    mixed = mean(fresh) - mean(e.pick.net for e in R) if 0 < q < 1 else None
    assert delta-expected == q*(1-q)*(mixed or ZERO)
    gross = -sum((e.pick.gross for e in R),ZERO)/K
    fees = sum((e.pick.gross-e.pick.net for e in R),ZERO)/K
    assert delta == gross + fees
    var = ZERO
    if K > 1:
        S2 = sum(((e.pick.net-mu)**2 for e in E),ZERO)/(K-1)
        var = len(R)*(K-len(R))*S2/(K**3)
    return dict(start=window.start, K=K, r=len(R), q=q, original=mu, skip=skipped,
                delta=delta, expected=expected, adjusted=delta-expected, mixed=mixed,
                contribution=contrib, gross=gross, avoided_cost=fees, control_variance=var)


def summarize(windows):
    status = Counter(w.status for w in windows)
    scored = [w for w in windows if w.status == 'complete']
    leaders = [e for w in scored for e in w.events]
    all_eligible = [e for w in windows for e in w.events]
    data = [priced(w) for w in scored]
    n = len(data)
    names = ('original','skip','delta','expected','adjusted','mixed','gross','avoided_cost','q')
    out = {key:mean(d[key] for d in data if d[key] is not None) for key in names}
    out['status'] = dict(status)
    out['elapsed'] = len(windows)
    out['eligible'] = inventory(all_eligible)
    out['scored'] = inventory(leaders)
    out['support'] = [w.start for w in scored]
    out['outcomes'] = signs([e.pick.net for e in leaders])
    out['skipped_outcomes'] = signs([e.pick.net for e in leaders if e.repeat])
    out['start_signs'] = {key:signs([d[key] for d in data]) for key in ('delta','original','skip')}
    out['mixed_count'] = sum(d['mixed'] is not None for d in data)
    out['control_variance'] = sum((d['control_variance'] for d in data),ZERO)/n**2 if n else None
    out['pooled_delta'] = mean(-e.pick.net if e.repeat else ZERO for e in leaders)
    out['contributions'] = {b:mean(d['contribution'].get(b,ZERO) for d in data)
                            for b in out['scored']['repeated_bases']}
    out['muted'] = {b:out['delta']-c for b,c in out['contributions'].items()}
    if n:
        assert sum(out['contributions'].values(),ZERO) == out['delta']
        assert out['delta'] == out['skip'] - out['original']
        assert out['delta'] == out['gross'] + out['avoided_cost']
        best = max(d['delta'] for d in data)
        out['best_starts'] = [d['start'] for d in data if d['delta'] == best]
    else:
        out['best_starts'] = []
    out['drop_best'] = (out['delta']*n - best)/(n-1) if n > 1 else None
    out['starts'] = data
    return out


def control(windows, *, exact=False, limit=100000):
    """Compare equal-count omissions to observed effect on identical support.

    One random.Random stream in schedule-major order. Consume sample() calls
    even at deterministic r=0 or r=K. Compare only the final differences with
    tolerance in pp. The optional exact check enumerates positional subsets.
    """
    data = [w.events for w in windows if w.status == 'complete']
    n = len(data)
    if not n:
        return dict(draws=0, below=0, ties=0, above=0, at_least=None)
    weights = [tuple(-e.pick.net/(n*len(row)) for e in row) for row in data]
    scale = lcm(*(v.denominator for row in weights for v in row))
    terms = [tuple(int(v*scale) for v in row) for row in weights]
    r = [sum(e.repeat for e in row) for row in data]
    indices = [range(len(row)) for row in data]
    actual = sum(row[i] for row,events in zip(terms,data)
                 for i,e in enumerate(events) if e.repeat)
    assert Q(actual,scale) == mean(priced(w)['delta'] for w in windows if w.status == 'complete')
    possible = prod(comb(len(row),count) for row,count in zip(data,r))
    def schedules():
        if exact:
            if possible > limit:
                raise ValueError('exact support exceeds cap')
            yield from product(*(combinations(idx,count) for idx,count in zip(indices,r)))
        else:
            rng = random.Random(17281)
            for _ in range(10000):
                yield [rng.sample(idx,count) for idx,count in zip(indices,r)]
    ties = above = total = squared = draws = 0
    prefix = []
    for chosen in schedules():
        value = sum(row[i] for row,idx in zip(terms,chosen) for i in idx)
        diff = value - actual
        if abs(diff)*TOL.denominator <= scale*TOL.numerator:
            ties += 1
        elif diff > 0:
            above += 1
        if draws < 3:
            prefix.append(tuple(tuple(idx) for idx in chosen))
        draws += 1
        total += value
        squared += value*value
    mu = Q(total,draws*scale)
    variance = Q(squared,draws*scale*scale)-mu*mu
    if exact:
        assert possible == draws
        assert mu == mean(priced(w)['expected'] for w in windows if w.status == 'complete')
        assert variance == summarize(windows)['control_variance']
    return dict(draws=draws, possible=possible, below=draws-above-ties, ties=ties, above=above,
                at_least=Q(above+ties,draws), mean=mu, variance=variance, prefix=prefix)


def analyze(raw, through, *, simulated=False, exact=False):
    windows = transition(raw,through)
    out = summarize(windows)
    out['remaining'] = LAST-through
    out['halves'] = []
    for a,b in [(9,34),(35,60)]:
        half = summarize([w for w in windows if a<=w.start<=b])
        half['bounds'] = [a,b]
        half['remaining'] = 26-half['elapsed']
        out['halves'].append(half)
    if simulated:
        out['simulation'] = control(windows)
    if exact:
        out['exact'] = control(windows,exact=True)
    return out

