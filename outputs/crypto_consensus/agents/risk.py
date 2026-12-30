"""Two independent mandatory votes. Each one rejects missing or stale proof."""
from __future__ import annotations

from decimal import Decimal

from agents.common import Context, fresh, missing, number, vote
from agents.proof import migration_problem, recent_sale, route_risk
from core.models import Candidate, MAX_AGE, Vote

MIN_DEPTH = 25_000
MIN_AGE_MINUTES = 10
MIN_LOCKED = 99
MAX_TOP10 = 40
MAX_SINGLE = 10


def rug_issues(c: Candidate, now: float) -> list[str]:
    """Pool and distribution filters are part of the contract veto, never a bonus."""
    issues = []
    if not fresh(c.audit_at, now, 600):
        issues.append("missing/stale audit")
    if not fresh(c.observed_at, now, MAX_AGE):
        issues.append("stale quote")
    if c.contract_safe is not True:
        issues.append("contract flagged" if c.contract_safe is False else "contract unknown")
    if c.mint_disabled is not True:
        issues.append("mint authority on" if c.mint_disabled is False else "mint unknown")
    if c.freeze_disabled is not True:
        issues.append("freeze on" if c.freeze_disabled is False else "freeze unknown")
    if not number(c.largest_pct, 1e-12, MAX_SINGLE):
        issues.append(f"largest wallet {c.largest_pct:.2f}% (limit 10%)"
                      if number(c.largest_pct, 1e-12, 100) else "largest wallet share unverified")
    if not number(c.top10_pct, 1e-12, MAX_TOP10):
        issues.append(f"top ten hold {c.top10_pct:.2f}% (limit 40%)"
                      if number(c.top10_pct, 1e-12, 100) else "top ten share unverified")
    if number(c.largest_pct) and number(c.top10_pct) and not (
        c.largest_pct <= c.top10_pct <= 10 * c.largest_pct + 1e-6
    ):
        issues.append("inconsistent distribution")
    if not number(c.lp_locked_pct, MIN_LOCKED, 100):
        issues.append(f"LP lock {c.lp_locked_pct:.2f}% (minimum 99%)"
                      if number(c.lp_locked_pct, 0, 100) else "LP lock unverified")
    if not number(c.liquidity_usd, MIN_DEPTH):
        issues.append(f"pool depth ${c.liquidity_usd:,.0f} (minimum $25k)"
                      if number(c.liquidity_usd) else "pool depth unverified")
    if not number(c.age_minutes, MIN_AGE_MINUTES):
        issues.append(f"pool age {c.age_minutes:.1f} min (minimum 10)"
                      if number(c.age_minutes) else "pool age unverified")
    if (number(c.dev_rugs) and c.dev_rugs > 0) or (number(c.dev_dumps) and c.dev_dumps > 0):
        issues.append("deployer risk observed")
    return issues


async def rug_guard(ctx: Context) -> Vote:
    c = ctx.token
    issues = rug_issues(c, ctx.now)
    if not issues and not recent_sale(c, ctx.now):
        issues.append("no recent attributable sale in this pool")
    if issues:
        reason = ", ".join(issues)
        return vote("RUG_GUARD", False, 0 if not fresh(c.audit_at, ctx.now, 600) else 98, reason)
    return vote("RUG_GUARD", True, 85,
                f"Authorities off, largest {c.largest_pct:.1f}%, top ten {c.top10_pct:.1f}%, LP {c.lp_locked_pct:.1f}%")


async def macro_chief(ctx: Context) -> Vote:
    c = ctx.token
    if ctx.halted or not number(ctx.equity, float(ctx.limits.floor)):
        return vote("MACRO_CHIEF", False, 100, "Equity circuit breaker active")
    if (not fresh(c.macro_at, ctx.now, 600) or not number(c.btc_change_pct, -100, 1000)
            or not number(c.sol_change_pct, -100, 1000) or not number(c.volatility_pct, 0, 1000)):
        return missing("MACRO_CHIEF", "BTC/SOL trend or 24h range missing or stale")
    ok = c.btc_change_pct > -6 and c.sol_change_pct > -10 and c.volatility_pct < 20
    if ok:
        # A missing optional source receives its own NO. An observed mismatch,
        # pause, stale affirmative proof or incomplete exit is a critical risk.
        if c.migration_verified is not None and (issue := migration_problem(c, ctx.now)):
            return vote("MACRO_CHIEF", False, 100, "Migration check failed · " + issue)
        if ctx.stale or ctx.positions >= 3:
            return vote("MACRO_CHIEF", False, 100, "Portfolio marks or position limit block a new trade")
        if (not number(ctx.plan.amount, float(ctx.limits.min_entry), float(ctx.limits.max_entry))
                or ctx.plan.amount > ctx.cash
                or Decimal(str(ctx.plan.amount)) * 10 > Decimal(str(ctx.equity))):
            return vote("MACRO_CHIEF", False, 100, "Order outside current account limits")
        if issue := route_risk(c, ctx.plan, ctx.now):
            return vote("MACRO_CHIEF", False, 100, issue)
    return vote("MACRO_CHIEF", ok, 90,
                f"24h BTC {c.btc_change_pct:+.1f}% SOL {c.sol_change_pct:+.1f}% range {c.volatility_pct:.1f}%")
