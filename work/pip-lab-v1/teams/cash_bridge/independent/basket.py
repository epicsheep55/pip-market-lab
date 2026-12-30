"""Independent arithmetic on the pinned historical tapes only. Python 3.12."""
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal as D, ROUND_FLOOR, getcontext
import csv
import hashlib
from pathlib import Path

HOME = Path(__file__).resolve().parent
BRIDGE = HOME.parent
LAB = BRIDGE.parents[1]
PRIOR = BRIDGE.parent / 'creative_contributions'
getcontext().prec = 42
Z = D(0)
RATES = {'standard': D('0.0005'), 'stress': D('0.002')}
TINY = D('1e-24')
VERIFY = D('1e-22')
PINNED = {
    'multi_asset/Adjusted.csv': '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58',
    'multi_asset/results/Targets.csv': '41dd998e63966a6ff4919bbc06dafce543c42768fb93787878133347529de6be',
    'adaptive_panel/Weights.csv': '20c9a28ba2f950dec3001db95ec2eb8548713bfcfc64699b00e9df5d82709f37',
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        yield from csv.DictReader(stream)


def cents(n):
    return n.quantize(D('.01'), rounding=ROUND_FLOOR)


def equal(a, b):
    if abs(a - b) > VERIFY:
        raise ValueError((a, b, a - b))


def read():
    for relative, expected in PINNED.items():
        if digest(LAB / relative) != expected:
            raise ValueError(f'Source changed at {relative}')
    tape = defaultdict(list)
    prev = ''
    for row in table(LAB / 'multi_asset/Adjusted.csv'):
        day = row.pop('Date')
        assert day > prev
        prev = day
        if '2017-01' <= day[:7] <= '2026-06':
            stocks = {s: D(v) for s, v in row.items()}
            assert len(stocks) == 24 and all(x.is_finite() and x > 0 for x in stocks.values())
            tape[day[:7]].append((day, stocks))
    assert len(tape) == 114 and sum(map(len, tape.values())) == 2385
    weights = defaultdict(dict)
    for relative, methods in [('multi_asset/results/Targets.csv', {'blend','spy','qqq'}),
                              ('adaptive_panel/Weights.csv', {'leader'})]:
        for row in table(LAB / relative):
            name, ym, symbol, w = (row[k] for k in ['strategy','month','symbol','weight'])
            if name in methods and ym in tape:
                bucket = weights[name,ym]
                assert symbol not in bucket and 0 <= D(w) <= 1
                bucket[symbol] = D(w)
        for method in methods:
            for ym in tape:
                assert (method, ym) in weights
                target = weights[method,ym]
                assert sum(target.values()) <= D('1.000000000000001')
                if method == 'leader':
                    equal_to_one = abs(sum(target.values()) - 1) <= D('1e-15')
                    assert 'CASH' in target and equal_to_one
                    del target['CASH']
                assert set(target) <= set(tape[ym][0][1])
    for ym in tape:
        weights['cash', ym] = {}
        weights['blend_no_spy', ym] = {s:w for s,w in weights['blend',ym].items() if s != 'SPY'}
    return dict(tape), dict(weights)


@dataclass
class Tickets:
    buys: int = 0
    sells: int = 0
    exits: int = 0
    volume: D = Z
    charges: D = Z
    receipts: D = Z


@dataclass
class Basket:
    cash: D
    rate: D
    units: dict = field(default_factory=dict)
    trades: Tickets = field(default_factory=Tickets)

    def quotes(self, prices):
        return {s: q * prices[s] for s, q in self.units.items()}

    def net(self, prices):
        market = sum((q * prices[s] for s, q in self.units.items()), Z)
        return self.cash + market * (1 - self.rate) - len(self.units)

    def post(self, prices, change):
        """Positive dollars buy, negative dollars sell. Fixed fee per filled symbol."""
        for s, v in change.items():
            if not v:
                continue
            now = self.units.get(s, Z) + v / prices[s]
            fee = 1 + self.rate * abs(v)
            self.trades.volume += abs(v)
            self.trades.charges += fee
            self.trades.receipts -= v + fee
            self.cash -= v + fee
            if v > 0:
                self.trades.buys += 1
            else:
                self.trades.sells += 1
            if abs(now) * prices[s] < TINY:
                assert v < 0
                self.trades.exits += 1
                del self.units[s]
            else:
                assert now > 0
                self.units[s] = now
        assert self.cash > -TINY
        if self.cash < 0:
            self.cash = Z

    def trim(self, prices, target):
        held = self.quotes(prices)
        base = self.cash + sum(held.values())
        order = {}
        for symbol, value in held.items():
            goal = target.get(symbol, Z) * base
            if not goal or value - goal >= 25:
                order[symbol] = goal - value
        self.post(prices, order)
        return bool(order)

    def add(self, prices, target):
        held = self.quotes(prices)
        base = self.cash + sum(held.values())
        request = {s: w * base - held.get(s, Z) for s, w in target.items()}
        demand = {s: v for s, v in request.items() if v >= 25}
        if demand and self.cash > len(demand):
            ticket_budget = (self.cash - len(demand)) / (1 + self.rate)
            scale = min(D(1), ticket_budget / sum(demand.values()))
            self.post(prices, {s: scale * v for s, v in demand.items()})

    def sell_all(self, prices):
        before = self.net(prices)
        sold = self.trim(prices, {})
        equal(before, self.cash)
        assert not self.units
        return sold
