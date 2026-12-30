"""PIP-14, a second reserve ledger on top of the frozen execution primitives."""
from dataclasses import dataclass
import hashlib
from math import isqrt
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
CORE = ROOT.parent / "core"
sys.path.insert(0, str(CORE))
from ledger import Credit, DOLLAR as U, MINIMUM, PRICE as P, WEEK, Settings, offer, require
from replay import Book, Prices, index, timestamp

PLAN = "4979ced4c40184e0f3053de1a847e4ca238641feff392df2116acd864cbb3192"
BASE = "ed836f5f14e638fd1cb6619e7d639a82903b12845b2948a74d6a665d25b87ac3"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def target(h):
    require(h >= 8*U, "high below starting amount")
    return isqrt(8*U*h)


def reserve(h):
    return h - target(h)


def gate(total, available):
    return min(total // 10, 820_000, available)


@dataclass
class Ratchet:
    high: int

    @property
    def minimum(self):
        return reserve(self.high)

    def settle(self, cleared, *, outstanding=0, held=0, unsettled=False):
        """Only passed cash counts. No marks or expected refunds enter this interface."""
        require(min(cleared, outstanding, held) >= 0, "negative input")
        if unsettled:
            return 0
        net = cleared - outstanding - held
        before = self.minimum
        require(net >= before, "debit would use protected Core")
        self.high = max(self.high, net)
        increase = self.minimum - before
        require(0 <= increase <= net - before, "reserve reversal")
        return increase


class CurveBook(Book):
    def __init__(self, initial, settings, strict=False):
        self.strict = strict
        self.ratchet = Ratchet(initial)
        self.transitions = []
        super().__init__("early_cash", initial, settings, trace=[])
        self.name = "settled_high_strict" if strict else "settled_high"
        require(self.sealed == self.ratchet.minimum and self.g == target(initial),
                "incorrect initial allocation")

    def budget(self):
        free = min(self.g, max(0, self.cash - self.ratchet.minimum - self.quarantine))
        allowed = min(free, target(self.ratchet.high))
        return gate(self.cash, allowed) if self.strict else allowed

    def enter(self, i, opens, signal, shadow):
        if self.strict:
            # The existing ceiling is an admission constraint. A refused signal
            # leaves the uninvested account intact and does not fake a trading loss.
            if signal[0] is not None:
                proposed = offer(signal[0], i, opens[signal[0]][i], self.budget(), self.settings)
                require(proposed is None and self.budget() < MINIMUM, "unexpected feasible buy")
                self.records["g_entry_blocked"] += 1
            return
        super().enter(i, opens, signal, shadow)

    def seal_residual(self, i):
        # Book.fail can be triggered at a delayed sale open, before settle().
        # Lock any newly cleared high before putting failed funds in quarantine.
        if not self.lots:
            self.lock(i)
        super().seal_residual(i)

    def lock(self, i):
        before = self.ratchet.high
        amount = self.ratchet.settle(self.cash)
        if amount:
            require(amount <= self.g and amount <= self.cash - before, "sweep used old cash")
            self.g -= amount
            self.sealed += amount
            self.sweeps += amount
            self.gpeak -= amount
            self.records["sweeps"] += 1
            self.log(i, "sweep", amount=amount, g=self.g, c=0, sealed=self.sealed)
        require(self.ratchet.minimum == self.sealed, "seal lost")
        if before != self.ratchet.high:
            self.transitions.append(dict(time=timestamp(i), prior_high=before,
                                         settled_high=self.ratchet.high, sealed=self.sealed,
                                         growth_balance=self.g, sweep=amount))

    def settle(self, i):
        if self.lots:
            return
        self.seal_residual(i)
        self.pending = 0
        self.peak_g_budget = max(self.peak_g_budget, self.budget())
        self.verify()

    def verify(self):
        super().verify()
        require(self.c == self.principal == self.ledger.net == self.ledger.spent == 0,
                "cash-only Core produced income")
        require(self.sealed == self.ratchet.minimum, "protected minimum mismatch")
        if not self.lots:
            require(self.g <= target(self.ratchet.high), "Growth exceeded high-water ceiling")
            require(self.cash == self.g + self.sealed + self.quarantine, "unexplained surplus")


def replay(prices, start, end, initial, settings, strict=False):
    """Use a calendar of prior completed decisions for the frozen trade clock."""
    b = CurveBook(initial, settings, strict)
    first, last = index(start), index(end)
    mid = (first + last)//2
    clock = range(first + (-first)%WEEK, last - 120 - settings.delay, WEEK)
    history = []
    for t in range(first, last):
        if t == mid:
            b.mid = b.last
        if b.lots:
            b.exit_due(t, prices.opens)
        if t in clock:
            if t != clock.start:
                history.append((t-WEEK, prices.shadow(t-WEEK, settings)))
            pending = prices.signal(t) if not b.lots else None
        if t-settings.delay in clock and pending:
            b.enter(t, prices.opens, pending, history)
        if b.lots:
            b.mark(t+1, prices.closes, t, check_stops=True)
    return b


def shock(start, prior_win):
    """Fully isolated artificial unit prices. Sale requirements apply independently."""
    name = "SYNTHETIC"
    s = Settings()
    b = CurveBook(start, s)
    before = b.sealed
    tape = {name: [100*P]*120 + [125*P]*2 + [125*P//2]*2}
    winner = None
    if prior_win:
        b.enter(0, tape, (name, False), [])
        winner = b.lots["g"]
        b.exit_due(120, tape)
        require(not b.lots and b.cash > start, "gain settlement failed")
    win = b.cash-start
    next_price = 125*P if prior_win else 100*P
    # A newly opened position at a different decision time after settlement.
    # Use abstract hours to avoid implying historical transaction timestamps.
    when = WEEK+1
    tape[name] = [next_price]*(when+2) + [next_price//2]*2
    b.enter(when, tape, (name, False), [])
    lot = b.lots["g"]
    initial_q, initial_fee = lot.units, lot.fee
    gross = lot.gross(next_price//2)
    attempted_mark = lot.mark(next_price//2, s)
    settled = b.ratchet.high
    sealed = b.sealed
    # Price has fallen at the close. Wait one hour before the sale.
    close = {name: [next_price//2]*(when+2)}
    b.mark(when+1, close, when, True)
    b.exit_due(when+2, tape)
    r = b.result()
    require(not b.active and b.sealed == sealed and b.ratchet.high == settled,
            "loss changed protected balance")
    require(bool(b.lots) == (gross < MINIMUM), "incorrect sale gate")
    strict = gate(start, target(start))
    return dict(start=start, initial_growth=target(start), initial_core=before,
                path="gain_then_gap" if prior_win else "gap_only",
                gain_entry_units_1e8=winner.units if winner else None,
                gain_entry_debit=winner.debit if winner else None,
                gain_buy_fee=winner.fee if winner else None,
                gain_sale_gross=winner.gross(125*P) if winner else None,
                gain_sale_fee=s.fee(winner.gross(125*P)) if winner else None,
                net_gain=win, next_high=settled, locked_core=sealed, new_sweep=sealed-before,
                growth_ceiling=target(settled), units_1e8=initial_q, buy_debit=lot.debit,
                buy_fee=initial_fee, gross_after_gap=gross, indicative_net_mark=attempted_mark,
                sale_permitted=not b.lots, sale_fee=s.fee(gross) if not b.lots else None,
                sale_net=attempted_mark if not b.lots else None, cash_including_locked=b.cash,
                cash_quarantined=b.quarantine, pending_dust=b.g, unresolved_mark=r["unsettled_mark"],
                account_mark=r["final_mark"], state=r["state"], free_growth=0,
                core_free_surplus=0, restart_credit=0, permanent_halt=b.frozen,
                strict_budget=strict, strict_buy_permitted=offer(name, 0, 100*P, strict, s) is not None,
                after_total_growth_loss=sealed, total_loss_restart_credit=0)


def restart_case(high, income=True, cross_high=False):
    """Separate income sensitivity after total Growth loss, never historical yield."""
    # At these chosen levels the loss of the full Growth ceiling is below 30%.
    lock = Ratchet(high)
    protected = lock.minimum
    require(protected * 10 > 7*high, "portfolio permanently frozen")
    liquid = protected
    credit = Credit()
    credit.close(5*U, 0, 1)  # Historical gains included in the original high.
    credit.fail(3)
    changes = []
    # Hypothetical settled receipts less expenses. No fees drawn from protected cash.
    for t, change in enumerate(([9*U, -3*U, (26 if cross_high else 10)*U] if income else []), 10):
        require(liquid + change >= lock.minimum, "fees needed protected funds")
        liquid += change
        delta = lock.settle(liquid)
        credit.close(change, t*2, t*2+1)
        changes.append(dict(net=change, total=liquid, new_lock=delta, sealed=lock.minimum,
                            free_core=liquid-lock.minimum))
    good = [(i*WEEK, v) for i, v in enumerate((U, U, -U, U), 1)]
    free = liquid - lock.minimum
    qualification = 5*WEEK
    eligibility = credit.available(free)
    seed, reason = credit.quote(qualification, good, free, target(lock.high))
    if seed:
        require(offer("SYNTHETIC", qualification+1, 100*P, seed, Settings()) is not None,
                "restart ticket too small")
        credit.commit(seed, qualification, good, free, target(lock.high))
        try:
            credit.commit(seed, qualification, good, free, target(lock.high))
        except ValueError:
            pass
        else:
            raise ValueError("duplicate commitment")
        credit.fail(qualification + 4)
    require(credit.available(free - seed) == 0, "restart reused")
    return dict(start_high=high, protected_after_loss=protected, changes=changes, prior_net=5*U,
                high_after=lock.high, locked_after=lock.minimum, pre_seed_surplus=free,
                eligible=eligibility, qualified_seed=seed, reason=reason, post_seed_surplus=free-seed,
                second_failure_capacity=0, strict_order_budget=gate(liquid, seed),
                strict_restart_permitted=offer("SYNTHETIC", qualification+1, 100*P,
                                               gate(liquid, seed), Settings()) is not None)

