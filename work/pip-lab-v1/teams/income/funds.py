"""PIP-19 synthetic and historical restart accounting. Money is integer micro-USDT."""
from dataclasses import dataclass
from math import isqrt
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
CORE = ROOT.parent / "core"
sys.path.insert(0, str(CORE))
from ledger import DOLLAR as U, MINIMUM, PRICE as P, WEEK, Settings, offer, require

STARTS = (8, 16, 100, 1_000)
COSTS = dict(base=Settings(), high=Settings(bps=50), fixed=Settings(fixed=50_000))
POLICIES = ("cash", "limited", "invalid_stale")
SYNTHETIC = 100 * P


def growth(h):
    require(h >= 8*U, "initial high below $8")
    return isqrt(8*U*h)


def reserve(h):
    return h - growth(h)


def basis(h, policy):
    require(policy in POLICIES, "unknown policy")
    return 0 if policy == "cash" else min(growth(h)//4, growth(h) - 8*U)


def strict_max(balance):
    return min(balance//10, 820_000)


def lowest_ticket(price, settings):
    lo, hi = 0, 8*U
    require(offer("test", 0, price, hi, settings), "ceiling cannot fit")
    while lo < hi:
        mid = (lo+hi)//2
        if offer("test", 0, price, mid, settings):
            hi = mid
        else:
            lo = mid+1
    return lo


def lowest_receipt(h, policy, free_needed):
    """Conditional on hypothetical cleared income, separate from actual funding feasibility."""
    b = basis(h, policy)
    prior = reserve(h) + b
    def free(amount):
        balance = prior + amount
        return balance - reserve(max(h, balance)) - b
    lo, hi = 0, free_needed
    while free(hi) < free_needed:
        hi *= 2
    while lo < hi:
        mid = (lo+hi)//2
        if free(mid) >= free_needed:
            hi = mid
        else:
            lo = mid+1
    require(free(lo-1) < free_needed <= free(lo), "receipt boundary")
    return lo


def qualified(when, failed, history):
    if when-failed < 4*WEEK:
        return "cooldown"
    tail = history[-4:]
    if len(tail) != 4 or any(t <= failed or t != when-(4-j)*WEEK or change is None
                              for j, (t, change) in enumerate(tail)):
        return "unproved"
    changes = [change for _, change in tail]
    if sum(v > 0 for v in changes) < 3 or sum(changes) <= 0:
        return "shadow"
    return "passed"


@dataclass
class Decision:
    reason: str
    amount: int = 0
    true_limit: int = 0
    principal_taken: int = 0
    eligible: int = 0
    correct_feasible: bool = False


class Book:
    """Starts immediately after total loss of the allocated Growth capital."""
    def __init__(self, h, policy, failure, marked_peak=None, old_deficit=0):
        self.policy = policy
        self.initial = self.h = h
        self.marked_peak = h if marked_peak is None else marked_peak
        require(self.marked_peak >= h and old_deficit >= 0, "invalid baseline")
        self.operating = basis(h, policy)
        self.cleared = self.opening = reserve(h) + self.operating
        self.previous = min(16*U, self.operating)
        self.peak_income = self.baseline = self.previous
        self.net = self.previous - old_deficit
        self.initial_net = self.net
        self.fail_time = failure
        self.committed_at = None
        self.frozen = False
        self.withdrawn = self.committed = self.quarantine = self.on_market = 0
        self.current = self.draws = self.growth_lost = 0
        self.max_dd = 0.0
        self.mark(self.cleared)
        self.verify()

    @property
    def locked(self):
        return reserve(self.h)

    @property
    def cash(self):
        return self.cleared - self.on_market - self.committed - self.quarantine

    @property
    def free(self):
        return 0 if self.on_market else max(0, self.cash-self.locked-self.operating)

    @property
    def eligible(self):
        if self.committed or self.on_market:
            return 0
        return max(0, min(self.free, self.current-self.draws, self.net-self.baseline-self.draws))

    def mark(self, value):
        require(value >= self.locked, "mark below cash reserve")
        self.marked_peak = max(self.marked_peak, value)
        self.max_dd = max(self.max_dd, 1-value/self.marked_peak)
        self.frozen |= value*10 <= self.marked_peak*7

    def market_budget(self, strict):
        if self.frozen or self.on_market or self.committed:
            return 0
        balance = max(0, min(self.operating, self.cash-self.locked))
        return min(strict_max(self.cash), balance) if strict else balance

    def open(self, debit, strict):
        require(0 < debit <= self.market_budget(strict), "ineligible Core debit")
        self.on_market = debit
        self.verify()

    def settle(self, pnl):
        """Pass net sale proceeds less the all-in opening debit."""
        if self.on_market:
            require(pnl >= -self.on_market, "position lost more than principal")
        else:
            require(pnl >= -self.free, "expense would consume operating or protected money")
        require(not self.committed, "seed pending")
        self.on_market = 0
        self.cleared += pnl
        self.current += pnl
        self.net += pnl
        self.peak_income = max(self.peak_income, self.net)
        prior = self.locked
        self.h = max(self.h, self.cleared)
        require(self.locked >= prior, "reversal")
        self.mark(self.cleared)
        self.verify()

    def withdraw(self, amount):
        require(not self.committed and 0 < amount <= self.free, "insufficient free surplus")
        self.cleared -= amount
        self.draws += amount
        self.withdrawn += amount
        self.mark(self.cleared)
        self.verify()

    def decision(self, when, history, price, settings, strict):
        if self.frozen:
            return Decision("permanent_halt")
        if self.committed:
            return Decision("already_funded")
        if self.on_market:
            return Decision("unsettled")
        if price is None:
            return Decision("no_growth_signal")
        result = qualified(when, self.fail_time, history)
        if result != "passed":
            return Decision(result)
        allowed = min(self.eligible//2, 8*U)
        seed = allowed
        if self.policy == "invalid_stale":
            # Negative control deliberately relabels old operating capital as profit.
            seed = min(max(0, self.previous+self.current-self.draws)//2,
                       self.cash-self.locked, 8*U)
        if strict and strict_max(self.cash) < MINIMUM:
            return Decision("order_cap", true_limit=allowed, eligible=self.eligible)
        if not seed:
            return Decision("unfunded", true_limit=allowed, eligible=self.eligible)
        proposed = offer("Growth", when+settings.delay, price, seed, settings)
        if proposed is None:
            return Decision("below_minimum", true_limit=allowed, eligible=self.eligible)
        valid = offer("Growth", when+settings.delay, price, allowed, settings) is not None
        return Decision("candidate", seed, allowed, max(0, seed-self.free), self.eligible, valid)

    def commit(self, when, history, price, settings, strict):
        decision = self.decision(when, history, price, settings, strict)
        require(decision.reason == "candidate", "restart refused")
        if self.policy != "invalid_stale":
            require(decision.amount <= self.eligible//2 and not decision.principal_taken,
                    "invalid funding source")
        self.committed = decision.amount
        self.committed_at = when + settings.delay
        self.verify()
        return decision

    def refail(self, when):
        require(self.committed > 0 and self.committed_at is not None
                and when >= self.committed_at > self.fail_time, "no new funded cycle")
        self.cleared -= self.committed
        self.growth_lost += self.committed
        self.committed = self.current = self.draws = 0
        self.committed_at = None
        self.fail_time = when
        self.baseline = self.peak_income
        self.mark(self.cleared)
        self.verify()

    def verify(self):
        require((self.committed_at is None) == (self.committed == 0), "funding clock mismatch")
        require(self.cash >= self.locked and self.locked >= reserve(self.initial),
                "protected cash spent")
        require(self.cleared == self.opening + self.net-self.initial_net -
                self.withdrawn-self.growth_lost, "account does not reconcile")
        require(self.h >= self.initial and self.marked_peak >= self.h, "peak reset")
        require(self.eligible <= self.free, "income exceeds free cash")

