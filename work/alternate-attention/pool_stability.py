"""Pool stability research. No positions, transaction capabilities or orders.

Use a dedicated instance per continuous live scanner. After each completed
batch call update(batch.research_quotes, now), then read(candidate, now).
A positive result is one experimental feature only. It never authorizes
trading. Depth is the DEX Screener USD field, not an executable quote.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
from itertools import islice
from math import isfinite

from data.migration import canonical_pump_address

MAX_GAP = 75
HORIZON = 300
MAX_ROWS = 512
MAX_MARKETS = 1024
MAX_POINTS = 32
MIN_SEPARATION = 20
MIN_SPAN = 120
MIN_POINTS = 5


@dataclass(frozen=True, slots=True)
class Reading:
    ready: bool
    passed: bool
    reason: str
    samples: int = 0
    seconds: float = 0.
    raw_drawdown_pct: float | None = None
    adjusted_drawdown_pct: float | None = None
    adjusted_change_pct: float | None = None
    stable: bool = False
    recovered: bool = False


@dataclass(frozen=True, slots=True)
class _Point:
    market: tuple[str, str, str, str]
    at: float
    usd: Decimal
    price: Decimal


def _valid(x, lower, upper):
    return type(x) in (int, float) and lower <= x <= upper and isfinite(x)


def _read(c, now):
    try:
        if (not _valid(now, 1, 10**11) or c.source != "live"
                or not _valid(c.observed_at, max(1, now-MAX_GAP), now)
                or not _valid(c.price, 1e-20, 1e10)
                or not _valid(c.liquidity_usd, 1e-12, 1e16)):
            return None
        fields = c.mint, c.pair, c.dex_id, c.quote_mint
        if (any(type(x) is not str or not 0 < len(x) <= 44 for x in fields)
                or len({c.mint, c.pair, c.quote_mint}) != 3
                or canonical_pump_address(c) is not True):
            return None
        return _Point(fields, c.observed_at, Decimal(str(c.liquidity_usd)), Decimal(str(c.price)))
    except (ValueError, AttributeError, TypeError, ArithmeticError):
        return None


def _drawdown(series):
    # Maximum ordered decline, including dips that have already rebounded.
    peak = series[0]
    worst = Decimal(0)
    for value in series:
        peak = max(peak, value)
        worst = max(worst, 100 * (peak-value) / peak)
    return worst


def _score(points):
    latest = points[-1]
    spaced = [latest]
    for p in reversed(points[:-1]):
        if spaced[-1].at - p.at >= MIN_SEPARATION:
            spaced.append(p)
    n, span = len(spaced), latest.at - spaced[-1].at
    if n < MIN_POINTS or span < MIN_SPAN:
        return Reading(False, False, "Need five spaced readings over two minutes", n, span)
    if len({(p.usd, p.price) for p in spaced}) < 3:
        return Reading(False, False, "Too few distinct depth and price updates", n, span)
    # Every accepted sample counts against a reset or a drawdown. A rapid
    # sequence cannot manufacture five readings, nor hide an intermediate dip.
    with localcontext() as ctx:
        ctx.prec = 64
        raw = [p.usd for p in points]
        adjusted = [p.usd / p.price.sqrt() for p in points]
        dd, loss = _drawdown(raw), _drawdown(adjusted)
        net = 100 * (adjusted[-1] - adjusted[0]) / adjusted[0]
        residual = 100 * (max(raw)-raw[-1]) / max(raw)
        stable = dd <= 8 and loss <= 2 and net >= -1
        recovered = dd >= 1 and 2 * residual <= dd
        if not stable:
            why = "Depth fell past the stability limit"
        elif not recovered:
            why = "No observed 1% contraction with half recovered"
        else:
            why = "Depth withstood and recovered from a contraction"
        return Reading(True, stable and recovered, why, n, span, float(dd),
                       float(loss), float(net), stable, recovered)


class PoolStability:
    """Bounded memory. Never combine a mint's pools or omit a known conflict."""

    def __init__(self):
        self._rows = {}
        self._current = set()
        self._clock = 0

    def clear(self):
        self._rows.clear()
        self._current.clear()
        self._clock = 0

    def update(self, candidates, now: float):
        self._current.clear()
        if not _valid(now, 1, 10**11) or now < self._clock:
            self.clear()
            return
        self._clock = now
        try:
            batch = list(islice(candidates, MAX_ROWS+1))
        except (TypeError, ValueError):
            self.clear()
            return
        if len(batch) > MAX_ROWS:
            self.clear()
            return
        current, bad = {}, set()
        for c in batch:
            mint = getattr(c, "mint", None)
            if type(mint) != str or not 1 <= len(mint) <= 44:
                continue
            p = _read(c, now)
            if p is None or mint in current and current[mint] != p:
                bad.add(mint)
            else:
                current[mint] = p
        for mint in bad:
            self._rows.pop(mint, None)
        for mint, p in current.items():
            if mint in bad:
                continue
            points = self._rows.get(mint, [])
            if points:
                prev = points[-1]
                if p.at < prev.at or (p.at == prev.at and p != prev):
                    self._rows.pop(mint, None)
                    continue
                if prev.market != p.market or p.at-prev.at > MAX_GAP:
                    points = []
            if not points or p != points[-1]:
                points = [q for q in points if 0 <= p.at-q.at <= HORIZON] + [p]
            if len(points) > MAX_POINTS:
                # Reject oversampling instead of forgetting the oldest drop.
                self._rows.pop(mint, None)
                continue
            self._rows[mint] = points
            self._current.add(mint)
        # Scan completion may lag the observation by seconds. For markets
        # appearing now the gap applies between observation times. Only
        # evict absent markets against the end-of-batch clock.
        self._rows = {mint: pts for mint, pts in self._rows.items()
                      if 0 <= now-pts[-1].at <= MAX_GAP}
        if len(self._rows) > MAX_MARKETS:
            self.clear()

    def read(self, candidate, now: float) -> Reading:
        p = _read(candidate, now)
        if not p or now < self._clock or p.market[0] not in self._current:
            return Reading(False, False, "Fresh canonical PumpSwap observations required")
        points = self._rows.get(p.market[0], [])
        if not points or points[-1] != p:
            return Reading(False, False, "Market or snapshot changed")
        try:
            return _score(points)
        except ArithmeticError:
            return Reading(False, False, "Unusable depth history")

    async def shadow_vote(self, candidate, now: float):
        """Experimental ballot for offline comparisons. No active role is replaced."""
        value = self.read(candidate, now)
        # Use the standard missing-evidence code. The fixed nonzero value
        # denotes measured data only and has no statistical interpretation.
        return {"agent": "POOL_STABILITY", "vote": "YES" if value.passed else "NO",
                "confidence": 50 if value.ready else 0, "reason": value.reason}
