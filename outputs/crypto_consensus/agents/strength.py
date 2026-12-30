"""Three independent public-market voters. No account or network access."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from math import sqrt
from agents.common import fresh, missing, number, vote

MARKET = "strength-pool-v1"
ORIGINAL = "flip12-v1"
# Worker IDs are stable across the private process pipes and restart logs.
NAMES = {"X_SENTIMENT": "Price strength", "TG_SCANNER": "Pool stability",
         "DEV_WATCHER": "Holder stability"}
REQUIRED = frozenset({"RUG_GUARD", "MACRO_CHIEF", "MIGRATION", "LIQUIDITY_WARDEN",
                      "SNIPER_EXEC", "POSITION_SIZER", "EXIT_MANAGER", "DEV_WATCHER"})
WARNINGS = ("bad prior", "adverse", "dumping", "rug linked", "confirmed dump", "liquidity flagged",
            "high risk", "issuer sale", "deployer risk", "creator sale", "creator sold", "flagged prior",
            "unresolved project risk", "still active", "prior launches flagged", "invalid prior risk flag")


def warning(c):
    flags = c.dev_rugs, c.dev_dumps
    return (any(v is not None and (type(v) is not int or v != 0) for v in flags)
            or not isinstance(c.dev_status, str) or any(s in c.dev_status.lower() for s in WARNINGS))


def identity(c):
    return c.mint, c.pair, c.quote_mint, c.dex_id, c.token_program


@dataclass(frozen=True, slots=True)
class Point:
    pool: tuple
    cycle: int
    at: float
    observed_at: float
    price: float
    depth: float | None
    audit_at: float | None
    top: float | None
    largest: float | None
    mint_disabled: bool | None
    freeze_disabled: bool | None
    safe: bool | None


def point(c, cycle, at):
    return Point(identity(c), cycle, at, c.observed_at, c.price, c.liquidity_usd, c.audit_at,
                 c.top10_pct, c.largest_pct, c.mint_disabled, c.freeze_disabled, c.contract_safe)


@dataclass(frozen=True, slots=True)
class History:
    current: Point
    previous: tuple[Point, ...]
    flagged: bool
    verified: bool


def usable(ctx):
    h = ctx.market
    if not isinstance(h, History) or h.verified is not True or type(h.flagged) is not bool:
        return False
    p = h.current
    if (ctx.token.source != "live" or ctx.reference_only or not all(p.pool)
            or type(p.cycle) is not int or p.cycle < 1
            or p != point(ctx.token, p.cycle, p.at) or not fresh(p.at, ctx.now, 30)
            or not fresh(p.observed_at, ctx.now, 90) or not fresh(p.audit_at, ctx.now, 120)):
        return False
    last = 0
    at = 0
    for x in h.previous:
        if (x.pool != p.pool or type(x.cycle) is not int or not last < x.cycle < p.cycle
                or not at < x.at < p.at or not fresh(x.at, p.at, 3600)):
            return False
        last, at = x.cycle, x.at
    return True


def marks(h, *, holders=False):
    field = "audit_at" if holders else "observed_at"
    stamp = getattr(h.current, field)
    by = {}
    for p in (*h.previous, h.current):
        moment = getattr(p, field)
        if not fresh(moment, p.at, 120) or not fresh(moment, stamp, 3600):
            continue
        values = ((p.top, p.largest, p.mint_disabled, p.freeze_disabled, p.safe)
                  if holders else (p.price, p.depth))
        if moment in by and (values != by[moment] or any(type(v) is not type(w)
                            for v, w in zip(values, by[moment]))):
            return {}
        by[moment] = values
    if len(by) < 3 or stamp not in by or stamp - min(by) < 600:
        return {}
    return by


def _price_window(stamps, end):
    """Most recent complete pair of intervals, without inspecting prices."""
    # A mid-point five minutes ago can have no earlier match even if one
    # six minutes ago does. Prefer the newest usable middle, then the
    # newest start for that middle. Never retry based on a price or vote.
    if end not in stamps:
        return None
    for middle in sorted((t for t in stamps if 300 <= end - t <= 600), reverse=True):
        start = max((s for s in stamps if 300 <= middle - s <= 600), default=None)
        if start is not None:
            return start, middle, end
    return None


def strength(ctx):
    name = "X_SENTIMENT"
    if not usable(ctx):
        return missing(name, "Waiting for verified market history")
    h = ctx.market
    by = marks(h)
    times = _price_window(by, h.current.observed_at)
    if times is None:
        return missing(name, "Need three prices in this pool, each five to ten minutes apart")
    values = [by[t][0] for t in times]
    if not all(number(x, 1e-20, 1e16) for x in values):
        return missing(name, "Invalid pool price")
    a, b, c = map(lambda v: Decimal(str(v)), values)
    ok = a < b < c and a * Decimal("1.01") <= c <= a * Decimal("1.12")
    return vote(name, ok, 85, f"Three prices over {(times[2]-times[0])/60:.1f} min. "
                f"Total {(c/a-1)*100:+.2f}%. Requires two rises and 1% to 12% in total.")


def stability(ctx):
    name = "TG_SCANNER"
    if not usable(ctx):
        return missing(name, "Waiting for verified market history")
    by = marks(ctx.market)
    if not by or not all(number(v, 1e-20, 1e16) for row in by.values() for v in row):
        return missing(name, "Need three distinct pool readings spanning at least ten minutes")
    price, depth = by[min(by)]
    floor = min(d / depth * sqrt(price / p) for p, d in by.values())
    return vote(name, floor >= .95, 85, f"{len(by)} pool readings. Lowest price-adjusted depth "
                f"{floor*100:.2f}% of the first reading. Minimum 95%.")


def holders(ctx):
    name = "DEV_WATCHER"
    if warning(ctx.token) or getattr(ctx.market, "flagged", None) is True:
        return vote(name, False, 95, "Issuer warning on this token. Entry blocked.")
    if not usable(ctx):
        return missing(name, "Holder history unavailable or expired. Entry blocked.")
    by = marks(ctx.market, holders=True)
    if not by:
        return missing(name, "Need three separate holder checks over at least ten minutes")
    for top, largest, mint, freeze, safe in by.values():
        if any(v is False for v in (mint, freeze, safe)):
            return vote(name, False, 95, "Earlier contract or authority check failed")
        if (any(v is not True for v in (mint, freeze, safe))
                or not number(top, 1e-12, 100) or not number(largest, 1e-12, top)):
            return missing(name, "A holder or authority reading is incomplete")
    first, last = by[min(by)], by[max(by)]
    a, b = (Decimal(str(last[i])) - Decimal(str(first[i])) for i in (0, 1))
    ok = a <= Decimal(".50") and b <= Decimal(".25")
    return vote(name, ok, 85, f"{len(by)} checks. Top ten {a:+.2f} points, largest {b:+.2f}. "
                "Maximum increases 0.50 and 0.25 points.")


def qualified(decision):
    return (decision.approved and not decision.faults and not decision.vetoes
            and REQUIRED <= {v["agent"] for v in decision.votes if v["vote"] == "YES"})
