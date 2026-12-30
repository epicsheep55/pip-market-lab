"""Decimal accounting isolated from the policy, using split-adjusted fractional units."""
from decimal import Decimal as D, getcontext, ROUND_FLOOR

getcontext().prec = 34
ZERO = D(0)
INITIAL = D(40000)
LOCK = D(80000)
TARGET = D(4000)
MINIMUM = D(25)
TOL = D('1e-18')


def truncate(x):
    return (max(ZERO, x) + D("1e-9")).quantize(D(".01"), rounding=ROUND_FLOOR)


class Peak:
    def __init__(self, first=INITIAL, when="opening"):
        self.high, self.at = first, when
        self.max_loss, self.from_day, self.to_day = ZERO, "", ""

    def observe(self, day, balance):
        if balance > self.high:
            self.high, self.at = balance, day
        dd = (self.high - balance) / self.high
        if dd > self.max_loss:
            self.max_loss, self.from_day, self.to_day = dd, self.at, day


class Account:
    def __init__(self, rate, quotes):
        self.rate = rate
        self.quotes = quotes
        self.available = self.start = INITIAL
        self.safe = self.drawn = self.realized = ZERO
        self.orders, self.receivables = [], []
        self.qty, self.basis = {}, {}
        self.capital, self.economic = Peak(), Peak()
        self.low = self.high = INITIAL

    def prices(self, day):
        return {s: q*self.quotes[day][s] for s, q in self.qty.items()}

    def sums(self, day):
        market = sum(self.prices(day).values(), ZERO)
        due = sum((x[1] for x in self.receivables), ZERO)
        exit_cost = len(self.qty) + self.rate*market
        net = self.safe+self.available+due+market-exit_cost
        return net, market, due, exit_cost

    def buy(self, s, dollars, sizing, filled):
        assert sizing < filled and not self.receivables and dollars > 0
        count = dollars/self.quotes[filled][s]
        charge = 1 + self.rate*dollars
        self.available -= dollars + charge
        assert self.available >= -TOL
        if abs(self.available) < TOL:
            self.available = ZERO
        self.qty[s] = self.qty.get(s, ZERO) + count
        self.basis[s] = self.basis.get(s, ZERO) + dollars + charge
        self.orders.append(dict(day=filled, side='buy', ticker=s, signal=sizing,
            settled=filled, gross=dollars, fee=charge, units=count, closed=0, realized=ZERO))

    def sell(self, s, count, sizing, filled, settlement):
        assert sizing < filled < settlement and 0 < count <= self.qty[s]
        dollars = count*self.quotes[filled][s]
        charge = 1 + self.rate*dollars
        removed = self.basis[s]*count/self.qty[s]
        profit = dollars - charge - removed
        self.qty[s] -= count
        self.basis[s] -= removed
        closed = int(not self.qty[s])
        if closed:
            assert abs(self.basis[s]) < TOL
            del self.qty[s], self.basis[s]
        self.receivables.append((settlement, dollars-charge, profit))
        self.orders.append(dict(day=filled, side='sell', ticker=s, signal=sizing,
            settled=settlement, gross=dollars, fee=charge, units=count, closed=closed,
            realized=profit))

    def settle(self, day):
        for when, amount, profit in self.receivables:
            assert when == day
            self.available += amount
            self.realized += profit
        assert self.available >= -TOL
        self.receivables.clear()

    def protect(self, amount):
        assert ZERO <= amount <= self.available and self.safe + amount <= LOCK
        self.available -= amount
        self.safe += amount

    def pay(self, amount):
        assert ZERO <= amount <= min(TARGET, self.available + D('1e-9'))
        assert amount == truncate(amount)
        self.available -= amount
        self.drawn += amount
        if abs(self.available) <= D('1e-9'):
            self.available = ZERO

    def finish_day(self, day):
        net, market, due, exit_cost = self.sums(day)
        unrealized = market - exit_cost - sum(self.basis.values(), ZERO)
        pending_profit = sum((r[2] for r in self.receivables), ZERO)
        assert abs(net+self.drawn-self.start-unrealized-self.realized-pending_profit) < D('1e-6')
        assert net >= ZERO and self.available >= -TOL and self.safe >= ZERO
        self.capital.observe(day, net)
        self.economic.observe(day, net+self.drawn)
        self.low, self.high = min(self.low, net), max(self.high, net)
        return net
