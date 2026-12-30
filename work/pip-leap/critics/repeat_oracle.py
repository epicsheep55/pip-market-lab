"""Offline, synthetic-only oracle for a fixed, equal-count omission comparison.

Inputs are hand-built, validated leader packets (not raw exchange observations).
A slot contains checked teams with zero or one leader each, in category order.
A missing or invalid packet is None. A valid but empty packet is (). Quotes
represent the actual series of each individual pick. Missing exits are None.
No file, app, broker or network interfaces.
"""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction as Q
from itertools import combinations
from math import comb, lcm, prod
from random import Random

EPS = Q(1, 10**12)
MAX_STATES = 4096


def exact(x):
    if type(x) not in (int, str, Q):
        raise ValueError("use integer, fraction, or exact decimal text")
    return Q(x)


def average(seq):
    xs = tuple(seq)
    return sum(xs, Q(0)) / len(xs) if xs else None


def net(gross_pp):
    return exact(gross_pp) * Q(499, 500) - Q(1, 5)


@dataclass(frozen=True)
class Pick:
    team: int
    base: str
    gross: object
    quote: str = "USDT"


def valid_packet(packet):
    if not isinstance(packet, (list, tuple)) or len(packet) > 9:
        return False
    teams, bases = set(), set()
    for p in packet:
        if not isinstance(p, Pick) or type(p.team) is not int or not 0 <= p.team < 9:
            return False
        if not isinstance(p.base, str) or not p.base or p.base != p.base.strip().upper():
            return False
        if p.team in teams or p.base in bases or p.quote not in ("USDT", "USDC"):
            return False
        if p.gross is not None:
            try:
                if exact(p.gross) < -100:
                    return False
            except (ValueError, ZeroDivisionError):
                return False
        teams.add(p.team)
        bases.add(p.base)
    return True


@dataclass(frozen=True)
class Start:
    slot: int
    returns: tuple
    repeats: tuple
    names: tuple = ()

    def __post_init__(self):
        if type(self.slot) is not int or not 9 <= self.slot <= 60:
            raise ValueError("slot outside scored window")
        if not 1 <= len(self.returns) <= 9:
            raise ValueError("a stratum requires 1 to 9 leaders")
        object.__setattr__(self, "returns", tuple(exact(v) for v in self.returns))
        object.__setattr__(self, "repeats", tuple(self.repeats))
        if (len(set(self.repeats)) != self.m or
                any(type(i) is not int or not 0 <= i < self.k for i in self.repeats)):
            raise ValueError("invalid omission indices")
        if self.names and (len(self.names) != self.k or len(set(self.names)) != self.k):
            raise ValueError("invalid identity list")

    @property
    def k(self):
        return len(self.returns)

    @property
    def m(self):
        return len(self.repeats)

    @property
    def effect(self):
        return -sum((self.returns[i] for i in self.repeats), Q(0)) / self.k

    @property
    def expectation(self):
        return -average(self.returns) * self.m / self.k

    @property
    def variance(self):
        if self.m in (0, self.k):
            return Q(0)
        mu = average(self.returns)
        v = average((r - mu)**2 for r in self.returns)
        return v * self.m * (self.k - self.m) / (self.k**2 * (self.k - 1))

    @property
    def contrast(self):
        if self.m in (0, self.k):
            return None
        return (average(r for i, r in enumerate(self.returns) if i not in self.repeats)
                - average(self.returns[i] for i in self.repeats))


def classify(packets):
    """Packets cover every scheduled index from 7, with no calendar compaction."""
    if len(packets) > 54:
        raise ValueError("beyond scheduled index 60")
    history, rows, status, switches = [], [], {}, {}
    for slot, packet in enumerate(packets, start=7):
        leaders = tuple(sorted(packet, key=lambda p: p.team)) if valid_packet(packet) else None
        history.append(leaders)
        if slot < 9:
            status[slot] = "history" if leaders is not None else "invalid_history"
        elif leaders is None:
            status[slot] = "invalid"
        elif None in history[-3:-1]:
            status[slot] = "blocked"
        elif not leaders:
            status[slot] = "empty"
        else:
            repeat, switch = [], []
            for i, p in enumerate(leaders):
                quotes = {q.quote for prior in history[-3:-1] for q in prior
                          if (q.base, q.team) == (p.base, p.team)}
                if quotes:
                    repeat.append(i)
                if quotes - {p.quote}:
                    switch.append(p.base)
            switches[slot] = tuple(switch)
            if any(p.gross is None for p in leaders):
                status[slot] = "unresolved"
            else:
                status[slot] = "scored"
                rows.append(Start(slot, tuple(net(p.gross) for p in leaders),
                                  tuple(repeat), tuple(p.base for p in leaders)))
    return tuple(rows), status, switches


def describe(rows):
    """Only the randomization comparison uses a tolerance. All other ties are exact."""
    if not rows:
        return dict(starts=0, original=None, skip=None, change=None)
    changes = [s.effect for s in rows]
    original = average(average(s.returns) for s in rows)
    primary = average(changes)
    removed = [s.returns[i] for s in rows for i in s.repeats]
    out = dict(starts=len(rows), original=original, skip=original+primary, change=primary,
               wins=sum(x > 0 for x in changes), ties=changes.count(0),
               losses=sum(x < 0 for x in changes), omissions=len(removed),
               avoided_losses=sum(x < 0 for x in removed), missed_gains=sum(x > 0 for x in removed),
               flat_omissions=removed.count(0),
               mixed_contrast=average(s.contrast for s in rows if 0 < s.m < s.k),
               halves=(average(s.effect for s in rows if s.slot <= 34),
                       average(s.effect for s in rows if s.slot >= 35)),
               drop_best=(sum(changes)-max(changes))/(len(rows)-1) if len(rows)>1 else None)
    if all(s.names for s in rows):
        terms = Counter()
        out["bases"] = len({b for s in rows for b in s.names})
        for s in rows:
            for i in s.repeats:
                terms[s.names[i]] -= s.returns[i] / (s.k * len(rows))
        out["without"] = {base: primary - contribution for base, contribution in terms.items()}
    return out


def compare(rows, simulate=False):
    """Compute exact multiplicities only when every prefix fits MAX_STATES.

    A failed prefix leaves its full suffix unprocessed. No partially enumerated
    probability is exposed. Analytic moments and optional seeded draws remain
    defined, as they do not require convolution. Time costs at most 52 times
    MAX_STATES times 126 integer products, plus independent optional draws.
    """
    rows = tuple(rows)
    if not rows:
        return dict(starts=0, schedules=0, support=None, observed=None, expected=None,
                    centered=None, variance=None, inclusive=None, simulation=None,
                    unprocessed=(), reason="no complete populated starts")
    if any(a.slot >= b.slot for a, b in zip(rows, rows[1:])):
        raise ValueError("provide distinct starts in scheduled order")
    n = len(rows)
    expected = average(s.expectation for s in rows)
    variance = sum(s.variance for s in rows) / n**2
    observed = average(s.effect for s in rows)
    schedules = prod(comb(s.k, s.m) for s in rows)
    result = dict(starts=n, schedules=schedules, observed=observed, expected=expected,
                  centered=observed-expected, variance=variance, support=None,
                  inclusive=None, simulation=None, unprocessed=(), reason=None)
    # Integer contributions with a shared denominator. No monetary rounding.
    grid = lcm(*(s.k * v.denominator for s in rows for v in s.returns))
    units = tuple(tuple(-v.numerator * (grid // (s.k * v.denominator))
                        for v in s.returns) for s in rows)
    scale = n * grid
    target = sum(sum(cost[i] for i in s.repeats) for cost, s in zip(units, rows))
    assert Q(target, scale) == observed

    def direction(value):
        delta = (value - target) * EPS.denominator
        return 1 if delta > scale else (-1 if delta < -scale else 0)

    if simulate:
        # Reproducibility convention: draw-major Python sample, all active
        # strata in order, including degenerate m=0 and m=K. Raw shares.
        rng = Random(17281)
        draws = 10000
        counts = Counter()
        for _ in range(draws):
            candidate = 0
            for cost, s in zip(units, rows):
                candidate += sum(cost[i] for i in rng.sample(range(s.k), s.m))
            counts[direction(candidate)] += 1
        result["simulation"] = dict(draws=draws, seed=17281, higher=counts[1],
                                    ties=counts[0], lower=counts[-1],
                                    inclusive=Q(counts[0]+counts[1], draws))

    frequencies = {0: 1}
    for j, (cost, s) in enumerate(zip(units, rows)):
        local = Counter(sum(cost[i] for i in indices)
                        for indices in combinations(range(s.k), s.m))
        assert sum(local.values()) == comb(s.k, s.m)
        nxt = {}
        for previous, weight in frequencies.items():
            for delta, multiplicity in local.items():
                total = previous + delta
                if total not in nxt and len(nxt) >= MAX_STATES:
                    result["unprocessed"] = tuple(t.slot for t in rows[j:])
                    result["reason"] = "exact support exceeded 4096 states"
                    return result
                nxt[total] = nxt.get(total, 0) + weight * multiplicity
        frequencies = nxt
    assert sum(frequencies.values()) == schedules
    assert Q(sum(k*v for k,v in frequencies.items()), scale*schedules) == expected
    assert Q(sum(k*k*v for k,v in frequencies.items()), scale**2*schedules) == variance + expected**2
    assert frequencies.get(target, 0) >= 1
    counts = Counter()
    for key, weight in frequencies.items():
        counts[direction(key)] += weight
    result.update(support={Q(k, scale): count for k, count in sorted(frequencies.items())},
                  higher=counts[1], ties=counts[0], lower=counts[-1],
                  exact_ties=frequencies[target],
                  inclusive=Q(counts[1] + counts[0], schedules))
    return result
