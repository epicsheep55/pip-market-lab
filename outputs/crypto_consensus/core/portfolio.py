"""Single-writer paper ledger. Both quote modes are simulations.

Cash, proceeds and cost basis are exact USD cents. Token quantities retain
Decimal precision. The mark is the estimated proceeds after a full sale.
"""
from __future__ import annotations

import json
import math
import os
import tempfile
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from decimal import Decimal, ROUND_DOWN, localcontext
from pathlib import Path

from agents.trade import estimated_round_trip_ok
from core.limits import BUDGET, FLOOR, MAX_ENTRY, MIN_ENTRY
from core.models import AGENTS, MAX_AGE, MAX_SLIPPAGE_PCT, Candidate, Decision, Plan
from core.voting_engine import tally
from core.storage import replace_file

D = Decimal
CENT, START = D("0.01"), BUDGET
MAX_OPEN, HALT_SECONDS, REENTRY_SECONDS = 3, 86400, 300


@contextmanager
def _ledger_math():
    # Marks span 1e-30 to 1e30. Preserve cents even across extreme price
    # ratios without changing Decimal precision for the rest of the engine.
    with localcontext(prec=80):
        yield


def _number(value) -> bool:
    return type(value) in (int, float) and -1e30 <= value <= 1e30


def _price(value) -> bool:
    return _number(value) and value >= 1e-30


def _fresh(at, now, age=MAX_AGE) -> bool:
    return _number(at) and 0 <= at <= now and now - at <= age


def _cents(dollars: Decimal) -> Decimal:
    return dollars.quantize(CENT, rounding=ROUND_DOWN)


def _consensus(decision: Decision) -> bool:
    """A caller cannot authorize a buy just by setting approved=True."""
    if (not isinstance(decision, Decision) or decision.approved is not True
            or decision.vetoes or decision.faults or not isinstance(decision.votes, tuple)
            or len(decision.votes) != len(AGENTS)):
        return False
    checked = tally(decision.votes)
    return checked.approved and checked.yes == decision.yes


@dataclass(frozen=True)
class ExitRules:
    """Fractions of net cost basis gained, and fractional drawdown from high."""
    first: float = 0.20
    second: float = 0.40
    trail: float = 0.10

    def __post_init__(self):
        if not (0 < self.first < self.second < math.inf and 0 < self.trail < 1):
            raise ValueError("Invalid profit tiers or trailing stop")


@dataclass
class _Lot:
    symbol: str
    entry: float
    price: float
    high: float
    quote_at: float
    principal: Decimal  # entry USD converted to the remaining tokens, net of costs
    cost: Decimal
    gas: Decimal
    fill_factor: Decimal
    tier: int = 0
    depth: float | None = None

    @property
    def qty(self) -> Decimal:
        return self.principal / D(str(self.entry))

    def net_proceeds(self, partial: bool = False) -> Decimal:
        # Divide last so a repeating token quantity (e.g. $1 / $19) doesn't
        # manufacture a cent of loss. Allow room for tiny token prices.
        amount = self.principal / 2 if partial else self.principal
        factor = self.fill_factor
        if self.depth is not None:
            # Mark against available quote reserves. Never make the original fill
            # assumption more favorable when the pool changes or gets thinner.
            notional = amount * D(str(self.price)) / D(str(self.entry))
            reserve = D(str(self.depth)) / 2
            factor = min(factor, D(".997") * max(D(0), reserve / (reserve + notional) - D(".001")))
        gross = amount * D(str(self.price)) * factor / D(str(self.entry))
        return max(D(0), gross - self.gas)

    def proceeds(self, partial: bool = False) -> Decimal:
        return _cents(self.net_proceeds(partial))

    @property
    def value(self) -> Decimal:
        return self.proceeds()


@dataclass
class _Book:
    mode: str
    cash: Decimal = START
    realized: Decimal = D(0)
    halt_until: float = 0
    lots: dict[str, _Lot] = field(default_factory=dict)
    cooldown: dict[str, float] = field(default_factory=dict)
    history: list[dict] = field(default_factory=list)
    equity_curve: list[dict] = field(default_factory=list)

    @property
    def equity(self) -> Decimal:
        return self.cash + sum(p.value for p in self.lots.values())

    def totals(self) -> dict:
        equity = self.equity
        return {"equity": float(equity), "realized": float(self.realized),
                "unrealized": float(equity - START - self.realized)}

    def record(self, now, mint, action, amount, pnl):
        pos = self.lots[mint]
        self.history.append({"at": now, "mint": mint, "symbol": pos.symbol,
                             "action": action, "price": pos.price,
                             "amount": float(amount), "pnl": float(pnl)})
        del self.history[:-256]

    def check(self):
        if (not self.cash.is_finite() or self.cash < 0 or not self.realized.is_finite()
                or not _number(self.halt_until) or self.halt_until < 0
                or len(self.lots) > MAX_OPEN or not all(map(_number, self.cooldown.values()))):
            raise ValueError("Invalid portfolio balances, timer, or position count")
        for mint, p in self.lots.items():
            if (not mint or not p.symbol or not all(map(_price, (p.entry, p.high, p.price)))
                    or p.high < max(p.price, p.entry) or not _number(p.quote_at)
                    or not 0 < p.principal <= MAX_ENTRY or not 0 < p.cost <= MAX_ENTRY
                    or not 0 < p.fill_factor <= 1 or not 0 <= p.gas <= D("0.10")
                    or (p.depth is not None and not _price(p.depth))
                    or p.tier not in (0, 1, 2)):
                raise ValueError("Invalid saved position")
        if self.cash + sum(p.cost for p in self.lots.values()) != START + self.realized:
            raise ValueError("Cash and cost basis do not reconcile to realized PnL")


@_ledger_math()
def _load(path: Path, mode: str) -> _Book:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.pop("version") != 1 or raw["mode"] != mode:
        raise ValueError("Wrong account format or market data mode")
    # Require every ledger field. Never implicitly fund a damaged account.
    if raw.keys() != asdict(_Book(mode)).keys():
        raise ValueError("Incomplete portfolio file")
    for key in ("cash", "realized"):
        raw[key] = D(str(raw[key]))
    for mint, p in raw["lots"].items():
        for key in ("principal", "cost", "gas", "fill_factor"):
            p[key] = D(str(p[key]))
        raw["lots"][mint] = _Lot(**p)
    book = _Book(**raw)
    book.check()
    return book


class Portfolio:
    """A paper account with segregated real-feed and mock state.

    Call mark once per batch before entering. A restart always requires fresh
    marks. The engine serializes calls and owns the worker lock.
    """
    def __init__(self, path: Path | None, mode: str = "live", *, rules=ExitRules()):
        if mode not in ("live", "mock"):
            raise ValueError("Expected live or mock market data")
        self.path = Path(path) if path is not None else None
        self.rules = rules
        self._book = (_load(self.path, mode) if self.path and self.path.exists()
                      else _Book(mode))
        self._marks: dict[str, float] = {}
        self._marks_at: dict[str, float] = {}

    def _commit(self, book: _Book, now: float):
        book.check()
        book.equity_curve.append({"at": now, **book.totals()})
        del book.equity_curve[:-256]
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            data = {"version": 1, **asdict(book)}
            temp = None
            try:
                with tempfile.NamedTemporaryFile("w", dir=self.path.parent,
                                                 encoding="utf-8", delete=False) as f:
                    temp = Path(f.name)
                    json.dump(data, f, default=str, allow_nan=False, separators=(",", ":"))
                    f.flush()
                    os.fsync(f.fileno())
                replace_file(temp, self.path)
            finally:
                if temp is not None:
                    temp.unlink(missing_ok=True)
        self._book = book

    def held(self) -> list[str]:
        return list(self._book.lots)

    @_ledger_math()
    def snapshot(self) -> dict:
        b = self._book
        positions = [
            {"mint": mint, "symbol": p.symbol, "entry": p.entry, "price": p.price,
             "qty": float(p.qty), "cost": float(p.cost), "value": float(p.value),
             "pnl": float(p.value - p.cost), "tier": p.tier, "quote_at": p.quote_at,
             "stale": mint not in self._marks}
            for mint, p in b.lots.items()
        ]
        return {"budget": float(BUDGET), "cash": float(b.cash), **b.totals(), "positions": positions,
                "mode": b.mode, "halt_until": b.halt_until,
                "history": deepcopy(b.history), "equity_curve": deepcopy(b.equity_curve),
                "stale": [p["mint"] for p in positions if p["stale"]]}

    @staticmethod
    def _breaker(book: _Book, now, events) -> bool:
        if now < book.halt_until:
            return True
        if book.equity < FLOOR:
            book.halt_until = now + HALT_SECONDS
            events.append(f"24h trading halt at ${book.equity:.2f} equity")
            return True
        if book.halt_until:
            events.append("24h halt expired, equity back above threshold")
            book.halt_until = 0
        return False

    def _manage(self, book, mint, now, events):
        p = book.lots[mint]
        while True:
            if p.value <= p.cost * D("0.85"):
                action = "HARD_STOP"
            elif p.tier and D(str(p.price)) <= D(str(p.high)) * (1 - D(str(self.rules.trail))):
                action = "TRAILING_STOP"
            elif p.tier == 0 and p.value >= p.cost * (1 + D(str(self.rules.first))):
                action = "TP1"
            elif p.tier == 1 and p.value >= p.cost * (1 + D(str(self.rules.second))):
                action = "TP2"
            else:
                return
            partial = action.startswith("TP")
            cost = _cents(p.cost / 2) if partial else p.cost
            proceeds = p.proceeds(partial)
            if partial:
                # A half sale still pays the entire fixed network fee.
                # Compare the actual net proceeds with its share of basis.
                target = self.rules.first if action == "TP1" else self.rules.second
                if proceeds < (p.cost / 2) * (1 + D(str(target))):
                    return
            pnl = proceeds - cost
            book.cash += proceeds
            book.realized += pnl
            book.record(now, mint, action, proceeds, pnl)
            events.append(f"{p.symbol} {action} · realized ${pnl:+.2f}")
            if partial:
                p.tier += 1
                p.principal /= 2
                p.cost -= cost
            else:
                del book.lots[mint]
                book.cooldown[mint] = now + REENTRY_SECONDS
            if self._breaker(book, now, events) or not partial:
                return

    @_ledger_math()
    def mark(self, marks: dict[str, float], now: float, marks_at: float | None,
             quote_times: dict[str, float] | None = None,
             depths: dict[str, float] | None = None, *, held_only: bool = False) -> list[str]:
        """Mark all holdings first. A halt freezes *all* fills, including exits."""
        if not _number(now) or now < 0:
            raise ValueError("Invalid clock")
        previous = self._marks, self._marks_at
        self._marks, self._marks_at = {}, {}
        book = deepcopy(self._book)
        events = []
        valid = {}
        times = {}
        if isinstance(marks, dict):
            for mint, price in marks.items():
                stamp = quote_times.get(mint) if quote_times else marks_at
                if _price(price) and _fresh(stamp, now):
                    valid[mint], times[mint] = price, stamp
        book.cooldown = {m: expiry for m, expiry in book.cooldown.items() if expiry > now}
        for mint, p in book.lots.items():
            if mint not in valid or times[mint] < p.quote_at:
                # An independent stop check may have completed during discovery.
                if (mint in valid and held_only is False and quote_times
                        and mint in previous[0] and _fresh(p.quote_at, now)):
                    valid[mint], times[mint] = p.price, p.quote_at
                    continue
                valid.pop(mint, None)
                events.append(f"{p.symbol} missing latest price, holding last mark")
                continue
            p.quote_at, p.price = times[mint], valid[mint]
            if depths and _price(depths.get(mint)):
                p.depth = depths[mint]
            p.high = max(p.price, p.high)
        if not self._breaker(book, now, events):
            for mint in list(book.lots):
                if mint in valid:
                    self._manage(book, mint, now, events)
                if book.halt_until:
                    break
        self._commit(book, now)
        if held_only:
            # Never invalidate a different candidate's fresh mark during its vote.
            for mint, price in previous[0].items():
                if mint not in book.lots and mint not in valid and _fresh(previous[1][mint], now):
                    valid[mint], times[mint] = price, previous[1][mint]
        self._marks, self._marks_at = valid, times
        return events

    @_ledger_math()
    def enter(self, candidate: Candidate, plan: Plan, decision: Decision,
              now: float) -> tuple[bool, str]:
        b = self._book
        if not _consensus(decision):
            return False, "Missing required consensus or risk veto"
        if b.halt_until or b.equity < FLOOR:
            return False, "Drawdown circuit breaker active"
        if candidate.source != b.mode:
            return False, "Account and quote modes differ"
        if (decision.binding is not None or b.mode == "live") and decision.binding != (candidate, plan):
            return False, "Decision does not match the candidate and plan"
        mint = candidate.mint
        if not isinstance(mint, str) or not mint.strip() or not candidate.symbol:
            return False, "Missing token identity"
        if mint in b.lots or mint in b.cooldown:
            return False, "Already held or in cooldown"
        if len(b.lots) >= MAX_OPEN:
            return False, "Three open positions"
        if (not _number(now) or not _fresh(self._marks_at.get(mint), now)
                or not _fresh(candidate.observed_at, now)
                or not _fresh(candidate.macro_at, now, 600)
                or not _fresh(candidate.audit_at, now, 600)
                or not _price(candidate.price) or candidate.price != self._marks.get(mint)
                or not self._marks.keys() >= b.lots.keys()
                or any(not _fresh(p.quote_at, now) for p in b.lots.values())):
            return False, "Missing, stale or mismatched market, audit or macro data"
        if (not isinstance(plan, Plan)
                or not all(map(_number, (plan.amount, plan.gas_usd, plan.fee_pct, plan.slippage_pct)))
                or not 0 <= plan.slippage_pct <= MAX_SLIPPAGE_PCT
                or not 0 <= plan.gas_usd <= .10 or not 0 <= plan.fee_pct <= 1):
            return False, "Invalid costs or excessive slippage"
        debit = D(str(plan.amount))
        if not (MIN_ENTRY <= debit <= min(MAX_ENTRY, b.cash, b.equity / 10) and debit == _cents(debit)):
            return False, f"Outside cash, equity or ${MIN_ENTRY:.2f}–${MAX_ENTRY:.2f} allocation limits"
        if not estimated_round_trip_ok(plan):
            return False, "Estimated round trip exceeds 5% before rent"
        gas = D(str(plan.gas_usd))
        factor = (1 - D(str(plan.fee_pct)) / 100) * (1 - D(str(plan.slippage_pct)) / 100)
        price = candidate.price
        principal = (debit - gas) * factor
        book = deepcopy(b)
        book.cash -= debit
        depth = candidate.liquidity_usd if _price(candidate.liquidity_usd) else None
        book.lots[mint] = _Lot(candidate.symbol, price, price, price, self._marks_at[mint],
                               principal, debit, gas, factor, depth=depth)
        # A quoted plan must not hide a worse exit through a shallow pool.
        if book.lots[mint].net_proceeds() < debit * D(".95"):
            return False, "Estimated pool exit loses more than 5% of the debit"
        if book.equity < FLOOR:
            return False, "Estimated costs would trip circuit breaker"
        book.record(now, mint, "BUY", debit, D(0))
        self._commit(book, now)
        return True, f"Paper buy {candidate.symbol} · ${debit:.2f} including costs"
