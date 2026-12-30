"""Independent chronological accounting for PIP-220.

The opening queue, sales and closing valuation are distinct operations. A trade
does not reserve cash until it executes. No decision uses any incomplete candle.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_CEILING
from math import sqrt
from statistics import fmean
from typing import NamedTuple

from archive import END, FEE, H, START, SYMS, N, ensure

ZERO = N(0)
PAR = N(40000)
NEG = N("0.85")
RATE = N("0.0775")
MONTHS = tuple(int(datetime(2025 + (8+i)//12, (8+i)%12+1, 1, tzinfo=UTC).timestamp())
               for i in range(16)) + (END,)
YEAR, SIXTEEN = MONTHS[11], MONTHS[15]
WINDOWS = dict(year=(START, YEAR), later=(YEAR, SIXTEEN), all16=(START, SIXTEEN),
               partial=(SIXTEEN, END))


def ascend(n):
    return n.to_integral_value(rounding=ROUND_CEILING)


def tick(rule, ref, bp, buying=False):
    steps = ref * (10000 + (bp if buying else -bp)) / (10000 * rule.tick)
    return (ascend(steps) if buying else steps // 1) * rule.tick


def budget(settled):
    return (settled * RATE * 100 // 1) / 100


def proposed(rule, ref, available, previous_turnover, bp):
    entry = tick(rule, ref, bp, True)
    lots = available // (entry * (1 + FEE) * rule.lot)
    amount = lots * rule.lot
    if not rule.legal(amount, entry):
        return "size"
    if not rule.legal(amount, tick(rule, NEG * entry, bp)):
        return "stop_size"
    if amount * entry * 100 > previous_turnover:
        return "turnover"
    return amount, entry


def piece(rule, price, remaining, limit):
    """Maximum legal whole lots, leaving either zero or a legal minimum."""
    if price <= 0:
        return ZERO
    unit_cost = price * rule.lot
    least = ascend(max(rule.fewest / rule.lot, rule.floor / unit_cost))
    held = remaining / rule.lot
    possible = min(held, rule.most // rule.lot, rule.ceiling // unit_cost)
    if limit is not None:
        possible = min(possible, limit // unit_cost)
    if 0 < held - possible < least:
        possible = held - least
    if possible < least:
        return ZERO
    result = possible * rule.lot
    ensure(rule.legal(result, price), "piece illegal")
    ensure(limit is None or result * price <= limit, "over sale limit")
    return result


def winner(vectors):
    growth = {name: v[-1] / v[-25] - 1 for name, v in vectors.items()}
    strong = sum(delta > 0 for delta in growth.values()) / len(growth)
    candidates = []
    for name, v in vectors.items():
        if strong >= .6:
            if growth[name] > 0 and v[-1] / v[-7] - 1 > 0:
                candidates.append((-growth[name], name))
        elif strong <= .4:
            mu = fmean(v[-24:])
            sd = sqrt(fmean((x-mu)**2 for x in v[-24:]))
            z = (v[-1] - mu) / sd if sd else 0
            changes = [y-x for x, y in zip(v[-15:-1], v[-14:])]
            distance = sum(abs(r) for r in changes)
            up = sum(max(r, 0) for r in changes) / distance if distance else .5
            if z < -1.75 and up < .4:
                candidates.append((z, name))
    return min(candidates)[1] if candidates else None


class Signals:
    """Cache only a requested decision. No look-forward when selecting."""
    def __init__(self, data):
        self.data = data
        self.cache = {}

    def __call__(self, when):
        if when not in self.cache:
            v = {s: [float(self.data[s][k].close) for k in range(when-168*H, when, H)]
                 for s in SYMS}
            self.cache[when] = winner(v)
        return self.cache[when]


class Event(NamedTuple):
    kind: str
    t: int
    D: int | str
    symbol: str
    reason: str
    qty: N | int
    px: N
    value: N
    left: N | None


@dataclass
class Holding:
    decision: int
    units: N
    entry: N
    trigger: int | None = None
    why: str = ""
    had_sale: bool = False

    def basis(self, amount=None):
        return (self.units if amount is None else amount) * self.entry * (1 + FEE)

    def due(self, t, previous_low):
        age = (t-self.decision)//H - 1
        if self.trigger is None and age > 0:
            if previous_low <= NEG * self.entry:
                self.why = "stop"
            elif age >= 24:
                self.why = "time"
            if self.why:
                self.trigger = t
        return self.trigger is not None

    def attempt(self, t, s, rule, opening, turnover, bp, limited):
        price = tick(rule, opening, bp)
        limit = turnover / 100 if limited else None
        units = piece(rule, price, self.units, limit)
        proceeds = units * price * (1-FEE)
        self.units -= units
        self.had_sale |= units > 0
        event = Event("sell", t, self.decision, s, self.why, units, price, proceeds, self.units)
        return event


class Summary(NamedTuple):
    cash: N
    settled: N
    marked: N | None
    open_units: dict
    queued: tuple
    partial: tuple


class Replay:
    def __init__(self, data, constraints, signal, slots, bp, method):
        self.data = data
        self.constraints = constraints
        self.signal = signal
        self.slots = slots
        self.bp = bp
        self.limited = method == "patient"
        ensure(method in ("patient", "immediate"), method)
        self.events = []
        self.pending = None
        self.open = {}
        self.cash = PAR
        self.gain = ZERO
        self.history = {}
        self.reviews = Counter()
        self.delay = {}
        self.dollars = {}

    def settled(self):
        return self.cash + sum(h.basis() for h in self.open.values())

    def decision(self, t, admissions):
        ensure(self.pending is None, "overlapping decision")
        if admissions is not None and t not in admissions:
            return
        if t + 25*H >= END:
            self.reviews["too_late"] += 1
            return
        if len(self.open) >= self.slots:
            self.reviews["full"] += 1
            return
        cap = budget(self.settled())
        if cap > self.cash:
            self.reviews["D_funding"] += 1
            return
        name = self.signal(t) if admissions is None else admissions[t]
        if name is None:
            self.reviews["no_signal"] += 1
            return
        if name in self.open:
            self.reviews["held"] += 1
            return
        last = self.data[name][t-H]
        check = proposed(self.constraints[name], last.close, cap, last.turnover, self.bp)
        if isinstance(check, str):
            self.reviews["D_" + check] += 1
        else:
            self.pending = (t, name, cap)

    def enter(self, t):
        d, s, earlier = self.pending
        self.pending = None
        ensure(d + H == t and s not in self.open and len(self.open) < self.slots, "entry timing")
        cap = min(earlier, budget(self.settled()))
        if cap > self.cash:
            self.reviews["E_funding"] += 1
            return
        test = proposed(self.constraints[s], self.data[s][t].open, cap,
                        self.data[s][t-H].turnover, self.bp)
        if isinstance(test, str):
            self.reviews["E_" + test] += 1
            return
        q, buy = test
        self.open[s] = h = Holding(d, q, buy)
        charge = h.basis()
        ensure(0 < charge <= cap <= self.cash, "purchase funding")
        self.cash -= charge
        self.events.append(Event("buy", t, d, s, "", q, buy, charge, q))
        self.reviews["bought"] += 1

    def sell(self, t):
        for s, h in list(self.open.items()):
            bars = self.data[s]
            if not h.due(t, bars[t-H].low):
                continue
            e = h.attempt(t, s, self.constraints[s], bars[t].open, bars[t-H].turnover,
                          self.bp, self.limited)
            self.events.append(e)
            self.delay[(t, s)] = (t-h.trigger)//H
            self.cash += e.value
            self.dollars[(t, s)] = e.value - h.basis(e.qty)
            self.gain += self.dollars[(t, s)]
            if not h.units:
                del self.open[s]

    def sample(self, t):
        total = self.settled()
        ensure(self.cash >= 0 and total == PAR + self.gain, "cash and basis do not reconcile")
        mark = self.cash
        for s, h in self.open.items():
            p = tick(self.constraints[s], self.data[s][t].close, self.bp)
            if not self.constraints[s].legal(h.units, p):
                mark = None
                break
            mark += h.units * p * (1-FEE)
        close = t + H
        self.history[close] = Summary(self.cash, total, mark,
            {s: h.units for s, h in self.open.items()},
            tuple(s for s, h in self.open.items() if h.trigger is not None),
            tuple(s for s, h in self.open.items() if h.had_sale))
        if close in MONTHS:
            self.events.append(Event("end", close, "", "", "", len(self.open),
                                     self.cash, total, mark))

    def replay(self, end=END, admissions=None, start=START):
        self.history[start] = Summary(PAR, PAR, PAR, {}, (), ())
        for t in range(start, end, H):
            if t % (6*H) == 0:
                self.decision(t, admissions)
            elif self.pending is not None:
                self.enter(t)
            self.sell(t)
            self.sample(t)
        return self


def passive(data, rules, slots, bp, method, end):
    symbol = "SOL"
    bars, r = data[symbol], rules[symbol]
    for reference, turnover in ((bars[START-H].close, bars[START-H].turnover),
                                (bars[START+H].open, bars[START].turnover)):
        check = proposed(r, reference, N(3100)*slots, turnover, bp)
        if isinstance(check, str):
            return Event("passive", end, START, symbol, "blocked", ZERO, ZERO, ZERO, ZERO)
    qty, paid = check
    h = Holding(START, qty, paid)
    sale = ZERO
    for t in range(end-24*H, end, H):
        if not h.units:
            break
        e = h.attempt(t, symbol, r, bars[t].open, bars[t-H].turnover, bp, method=="patient")
        sale += e.value - h.basis(e.qty)
    return Event("passive", end, START, symbol, "open" if h.units else "ok",
                 qty, paid, sale, h.units)
