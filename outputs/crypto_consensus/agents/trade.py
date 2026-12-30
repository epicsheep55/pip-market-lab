"""Position sizing and preliminary cost estimates. Mainnet routes have separate preflight."""
from __future__ import annotations

from decimal import Decimal, ROUND_CEILING, ROUND_DOWN, localcontext

from agents.common import Context, fresh, number, vote
from agents.proof import route_risk
from core.limits import MAX_ENTRY, MIN_ENTRY, Limits, limits_for
from core.models import Candidate, GAS_USD, MAX_AGE, MAX_SLIPPAGE_PCT, Plan, Vote


def make_plan(c: Candidate, book: dict) -> Plan:
    """Screening target. The mainnet signer caps the final debit including costs."""
    return plan_and_limits(c, book)[0]


def plan_and_limits(c: Candidate, book: dict) -> tuple[Plan, Limits]:
    """Use the same validated risk profile for allocation and all twelve voters."""
    if (not isinstance(book, dict) or not number(book.get("equity"))
            or not number(book.get("cash"))):
        raise ValueError("Unverified account values")
    limits = limits_for(book)
    equity = Decimal(str(book["equity"]))
    cash = Decimal(str(book["cash"]))
    calm = (number(c.btc_change_pct, -2, 100) and number(c.sol_change_pct, -3, 100)
            and number(c.volatility_pct, 0, 12))
    allocation = "0.05"
    if calm and number(c.liquidity_usd, 50000):
        allocation = "0.075"
    if calm and number(c.liquidity_usd, 100000) and number(c.whale_wallets, 3):
        allocation = "0.10"
    target = max(limits.min_entry, equity * Decimal(allocation))
    cap = min(limits.max_entry, cash, equity / 10)
    debit = max(Decimal(0), min(target, cap)).quantize(Decimal(".01"), rounding=ROUND_DOWN)
    # Equal-value, constant-product reserves. Add 10 bps for quote movement.
    amount = float(debit)
    slip = 100.0
    if number(c.liquidity_usd, 1):
        slip = round(100 * amount / (c.liquidity_usd / 2 + amount) + .10, 5)
    # Keep fixed estimates for paper and unauthenticated accounts. For a
    # verified mainnet mark, translate the 50,000-lamport network fee ceiling
    # to dollars. Account rent remains an additional preflight check.
    gas = GAS_USD if calm else round(GAS_USD + .01, 2)
    if (c.source == "live" and not book.get("reference_only")
            and number(book.get("sol_price"), .01, 100000)):
        cap_usd = Decimal("0.00005") * Decimal(str(book["sol_price"]))
        gas = float(cap_usd.quantize(Decimal(".0001"), rounding=ROUND_CEILING))
    return Plan(amount, slip, gas), limits


def _in_range(amount: float, minimum: Decimal, maximum: Decimal) -> bool:
    return (isinstance(minimum, Decimal) and isinstance(maximum, Decimal)
            and minimum.is_finite() and maximum.is_finite()
            and 0 < minimum <= maximum <= MAX_ENTRY
            and number(amount, 0, float(MAX_ENTRY))
            and minimum <= Decimal(str(amount)) <= maximum)


def _round_trip_gap(p: Plan, *, min_entry: Decimal = MIN_ENTRY,
                    max_entry: Decimal = MAX_ENTRY) -> Decimal | None:
    """Estimated percentage lost on an immediate sale, before token account rent.

    The entry budget includes one fixed network cost. Deduct another on sale.
    Keep full precision at the 5% boundary, before display/ledger rounding.
    """
    if (not isinstance(p, Plan) or not _in_range(p.amount, min_entry, max_entry)
            or not number(p.slippage_pct, 0, MAX_SLIPPAGE_PCT)
            or not number(p.fee_pct, 0, 1) or not number(p.gas_usd, 0, .10)):
        return None
    with localcontext(prec=60):
        debit, gas = Decimal(str(p.amount)), Decimal(str(p.gas_usd))
        factor = (1 - Decimal(str(p.fee_pct)) / 100) * (1 - Decimal(str(p.slippage_pct)) / 100)
        proceeds = (debit - gas) * factor ** 2 - gas
        return 100 * (debit - proceeds) / debit


def estimated_round_trip_ok(plan: Plan, *, min_entry: Decimal = MIN_ENTRY,
                            max_entry: Decimal = MAX_ENTRY) -> bool:
    """Independent cost check. A majority of ballots cannot waive the 5% limit."""
    gap = _round_trip_gap(plan, min_entry=min_entry, max_entry=max_entry)
    return gap is not None and 0 <= gap <= 5


async def position_sizer(ctx: Context) -> Vote:
    p = ctx.plan
    if ctx.reference_only:
        return vote("POSITION_SIZER", False, 0,
                    f"${p.amount:.2f} budget target only. No verified wallet session.")
    ok = (not ctx.halted and not ctx.stale and ctx.positions < 3
          and _in_range(p.amount, ctx.limits.min_entry, ctx.limits.max_entry)
          and p.amount <= ctx.cash
          and Decimal(str(p.amount)) * 10 <= Decimal(str(ctx.equity)))
    if not ok:
        return vote("POSITION_SIZER", False, 100, "Capacity, cash, equity or quote restriction")
    return vote("POSITION_SIZER", True, 100,
                f"${p.amount:.2f} target, {p.amount / ctx.equity:.1%} of equity, {ctx.positions}/3 open")


async def sniper_exec(ctx: Context) -> Vote:
    p = ctx.plan
    # Check the chart even in watch mode. The watcher never has an executable
    # quote, and a technical signal alone cannot count as entry approval.
    from agents.market import tech_setup
    trigger = await tech_setup(ctx)
    if ctx.reference_only:
        signal = "Trigger met" if trigger["vote"] == "YES" else "Trigger not met"
        quote = route_risk(ctx.token, p, ctx.now) or "Two-way quote checked"
        return vote("SNIPER_EXEC", False, 0,
                    f"{signal} · {trigger['reason']}. {quote}. "
                    f"Network estimate ${p.gas_usd:.4f} per leg before rent. No executable wallet quote.")
    if issue := route_risk(ctx.token, p, ctx.now):
        return vote("SNIPER_EXEC", False, 0, issue)
    if trigger["vote"] != "YES":
        return vote("SNIPER_EXEC", False, trigger["confidence"], "Entry trigger failed · " + trigger["reason"])
    ok = (fresh(ctx.token.observed_at, ctx.now, MAX_AGE) and number(ctx.token.price, 1e-20)
          and number(p.slippage_pct, 0, MAX_SLIPPAGE_PCT)
          and number(p.fee_pct, 0, 1) and number(p.gas_usd, 0, .10)
          and _in_range(p.amount, ctx.limits.min_entry, ctx.limits.max_entry))
    return vote("SNIPER_EXEC", ok, 74,
                f"Entry trigger met, quote age {ctx.now-ctx.token.quote_at:.0f}s, impact {ctx.token.impact_pct:.2f}%, "
                f"fee {p.fee_pct:.2f}%, network ${p.gas_usd:.4f} per leg before rent")


async def exit_manager(ctx: Context) -> Vote:
    p = ctx.plan
    gap = _round_trip_gap(p, min_entry=ctx.limits.min_entry, max_entry=ctx.limits.max_entry)
    estimate = ("No valid cost estimate" if gap is None else
                f"Estimated {gap:.3f}% round trip before rent, 5% cap")
    if ctx.reference_only:
        quote = route_risk(ctx.token, p, ctx.now) or "Full sale quote checked"
        return vote("EXIT_MANAGER", False, 0,
                    f"{estimate}. {quote}. Exit monitoring needs an active wallet.")
    # live.book.Book enforces the mainnet rules, Portfolio._manage handles isolated replays.
    if issue := route_risk(ctx.token, p, ctx.now):
        return vote("EXIT_MANAGER", False, 0, issue)
    ok = gap is not None and 0 <= gap <= 5 and number(ctx.token.price, 1e-20)
    return vote("EXIT_MANAGER", ok, 95, f"{estimate}. Stop -15%, take +20/+40%, 10% trail after TP1"
                if ok else f"{estimate}. No viable exit after estimated costs")
