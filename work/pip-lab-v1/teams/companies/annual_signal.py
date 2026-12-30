"""PIP-224. An offline annual screening calculation, with no order or price service."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext, ROUND_DOWN
from typing import Mapping

S = ("NVDA", "GOOGL")
YIELD = Decimal("0.03")
MAX_AGE = 395
FIELDS = ("year", "revenue", "operating_income", "net_income", "cfo", "capex", "diluted_shares", "sbc")


def require(test, msg):
    if not test:
        raise ValueError(msg)


@dataclass(frozen=True)
class Annual:
    """As disclosed in a single 10-K, with both years on the same share basis."""
    year: int
    revenue: int
    operating_income: int
    net_income: int
    cfo: int
    capex: int
    diluted_shares: int
    sbc: int

    @classmethod
    def read(cls, obj: Mapping):
        require(all(k in obj for k in FIELDS), "missing annual fields")
        return cls(*(obj[k] for k in FIELDS))

    def __post_init__(self):
        for f in FIELDS:
            value = getattr(self, f)
            require(type(value) is int and abs(value) < 10**13, "whole millions required")
        require(1900 <= self.year <= 2100, "fiscal label")
        require(min(self.revenue, self.diluted_shares) > 0, "denominator")
        require(min(self.capex, self.sbc) >= 0, "positive cash purchases and expense required")

    @property
    def cash(self):
        return self.cfo - self.capex


@dataclass(frozen=True)
class Filing:
    ticker: str
    end: date
    filed: date
    now: Annual
    before: Annual

    def __post_init__(self):
        require(self.ticker in S, "only NVDA and GOOGL")
        require(type(self.end) is date and type(self.filed) is date, "date")
        require(self.end.year == self.now.year == self.before.year + 1, "year pair")
        require(self.end < self.filed, "filing chronology")

    def tests(self):
        a, b = self.now, self.before
        return {"revenue": a.revenue > b.revenue,
                "margin": a.operating_income * b.revenue >= b.operating_income * a.revenue,
                "cash": a.cash > 0 and a.cash * b.diluted_shares > b.cash * a.diluted_shares}

    def boundary(self, factor: int):
        """Largest theoretical whole-cent price passing only the price condition."""
        require(type(factor) is int and 1 <= factor <= 10000, "unknown split")
        with localcontext() as ctx:
            ctx.prec = 60
            return (Decimal(max(0, self.now.cash)) /
                    (self.now.diluted_shares * factor * YIELD)).quantize(Decimal(".01"), rounding=ROUND_DOWN)


@dataclass(frozen=True)
class Close:
    """Historical raw USD closing price. No dividends or split back-adjustments."""
    ticker: str
    day: date
    raw_usd: Decimal
    basis: str
    split_from_report: int

    def __post_init__(self):
        require(self.ticker in S and type(self.day) is date, "security or date")
        require(self.basis == "RAW_USD", "price basis")
        require(type(self.raw_usd) is Decimal and self.raw_usd.is_finite() and
                0 < self.raw_usd < 10**9 and self.raw_usd.as_tuple().exponent >= -10,
                "price")
        require(type(self.split_from_report) is int and 1 <= self.split_from_report <= 10000,
                "split factor")


def month_screen(ticker, day, reports, price, *, session_verified, filings_complete, actions_complete):
    """Day must be verified offline as the final regular trading session by the caller.

    Supplied reports are as-filed snapshots. A future amendment cannot replace earlier
    dates. An upstream calendar must certify history through day, amendment handling
    and every effective split. This function provides a research tag, never an order.
    """
    require(ticker in S and type(day) is date, "security and date")
    if not all(v is True for v in (session_verified, filings_complete, actions_complete)):
        return "UNKNOWN_COVERAGE"
    reports = tuple(reports)
    require(all(isinstance(f, Filing) for f in reports), "filing types")
    usable = [f for f in reports if f.ticker == ticker and f.filed < day]
    if not usable:
        return "UNKNOWN_FILING"
    latest = max(usable, key=lambda f: f.filed)
    if sum(f.filed == latest.filed for f in usable) != 1:
        return "UNKNOWN_DUPLICATE"
    if any(f.now.year > latest.now.year for f in usable):
        return "UNKNOWN_AMENDMENT"
    if (day - latest.filed).days > MAX_AGE:
        return "UNKNOWN_STALE"
    if not all(latest.tests().values()):
        return "BUSINESS_MISS"
    if price is None:
        return "UNKNOWN_PRICE"
    require(isinstance(price, Close) and price.ticker == ticker and price.day == day, "mismatched price")
    with localcontext() as ctx:
        ctx.prec = 60
        minimum = YIELD * price.raw_usd * latest.now.diluted_shares * price.split_from_report
        return "RESEARCH_MATCH" if minimum <= latest.now.cash else "PRICE_MISS"
