"""Finite-precision paper accounting. Amounts are integer millionths of a USDT."""
from dataclasses import dataclass
from math import isqrt

DOLLAR = 1_000_000
PRICE = 100_000_000
DIVISOR = PRICE * PRICE // DOLLAR
MINIMUM = 5 * DOLLAR
WEEK = 168


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def ceildiv(a, b):
    return -(-a // b)


def growth_cap(equity, threshold):
    require(equity >= 0 and threshold >= 0, "negative allocation")
    return min(equity, isqrt(threshold * equity)) if threshold else equity


@dataclass(frozen=True)
class Settings:
    bps: int = 20
    fixed: int = 0
    delay: int = 1
    buffer: bool = True

    def __post_init__(self):
        require(0 <= self.bps < 10_000 and self.fixed >= 0 and self.delay in (1, 2),
                "unsupported cost or delay")

    def fee(self, gross):
        return self.fixed + ceildiv(self.bps * gross, 10_000)


@dataclass(frozen=True)
class Policy:
    threshold: int = 0
    traded: bool = False
    halts: bool = True
    legacy: bool = False
    cash: bool = False


POLICIES = {
    "cash": Policy(cash=True, halts=False),
    "legacy_cap": Policy(legacy=True, halts=False),
    "unsplit": Policy(halts=False),
    "halt_only": Policy(),
    "early_cash": Policy(8 * DOLLAR),
    "delay_cash": Policy(16 * DOLLAR),
    "early_traded": Policy(8 * DOLLAR, True),
    "delay_traded": Policy(16 * DOLLAR, True),
}


@dataclass
class Lot:
    name: str
    opened: int
    price: int
    units: int
    debit: int
    fee: int
    due: int
    reason: str = "timer"
    refused: bool = False

    def gross(self, price):
        return self.units * price // DIVISOR

    def mark(self, price, settings):
        gross = self.gross(price)
        return max(0, gross - settings.fee(gross))

    def schedule(self, when, why):
        if when < self.due:
            self.due = when
            self.reason = why


def offer(name, when, price, budget, settings):
    """Affordability under paper rounding. Return None instead of assuming a fill."""
    require(0 < price and 0 <= budget, "invalid bid")
    if budget <= settings.fixed:
        return None
    limit = (budget - settings.fixed) * 10_000 // (10_000 + settings.bps)
    units = limit * DIVISOR // price
    gross = ceildiv(units * price, DIVISOR)
    debit = gross + settings.fee(gross)
    require(0 <= debit <= budget, "debit exceeds budget")
    if units * price * (85 if settings.buffer else 100) < MINIMUM * DIVISOR * 100:
        return None
    return Lot(name, when, price, units, debit, settings.fee(gross), when + 120)


@dataclass
class Credit:
    """The only route from Core to a new Growth cycle. Deposits are never gains."""
    net: int = 0
    peak: int = 0
    failed: int | None = None
    baseline: int = 0
    since: int = 0
    spent: int = 0

    def close(self, profit, opened, sold):
        require(sold > opened, "unsettled Core position")
        self.net += profit
        self.peak = max(self.peak, self.net)
        if self.failed is not None and sold >= self.failed:
            self.since += profit if opened > self.failed else min(0, profit)

    def fail(self, when):
        require(self.failed is None, "duplicate failure")
        self.failed, self.baseline, self.since = when, self.peak, 0

    def available(self, cash_above_principal):
        if self.failed is None:
            return 0
        return max(0, min(self.net - self.baseline, self.since, cash_above_principal))

    def quote(self, when, shadow, cash_above_principal, cap):
        # Each shadow item is a decision hour and the signed dollar change in micros.
        if self.failed is None:
            return 0, "active"
        if when - self.failed < 4 * WEEK:
            return 0, "cooldown"
        recent = shadow[-4:]
        if len(recent) != 4 or any(i <= self.failed or i + WEEK > when or v is None
                                   for i, v in recent):
            return 0, "history"
        if any(i != when - (4-j)*WEEK for j, (i, _) in enumerate(recent)):
            return 0, "history"
        values = [v for _, v in recent]
        if sum(v > 0 for v in values) < 3 or sum(values) <= 0:
            return 0, "performance"
        eligible = self.available(cash_above_principal)
        if not eligible:
            return 0, "no_new_profit"
        return min(eligible // 2, 8 * DOLLAR, cap), "qualified"

    def commit(self, amount, when, shadow, cash_above_principal, cap):
        permitted, reason = self.quote(when, shadow, cash_above_principal, cap)
        require(reason == "qualified" and MINIMUM <= amount <= permitted,
                "restart amount or qualification failed")
        self.failed = None
        self.spent += amount
        self.since = 0

