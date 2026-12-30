"""Evidence shared by the independent voters, dashboard and signing-time recheck."""
from __future__ import annotations

from decimal import Decimal, localcontext

from agents.common import fresh, number
from core.models import Candidate, MAX_AGE, MAX_SLIPPAGE_PCT, Plan

QUOTE_TTL = 60
MIGRATION_TTL = 90


def count(x, minimum=0, maximum=1_000_000_000) -> bool:
    return type(x) is int and minimum <= x <= maximum


def recent_sale(c: Candidate, now: float) -> bool:
    """A new buy cannot refresh the last independent sale in this pool."""
    return (bool(c.mint and c.pair and c.creator) and count(c.seller_wallets, 1)
            and fresh(c.flow_at, now, MAX_AGE) and fresh(c.sale_at, now, MAX_AGE)
            and c.sale_at <= c.flow_at)


def migration_problem(c: Candidate, now: float) -> str:
    if c.migration_verified is not True:
        return c.migration_status or "No verified migration for this pool"
    if (not c.pair or not c.mint or c.migration_pool != c.pair or c.migration_mint != c.mint
            or not c.migration_source or c.dex_id != "pumpswap"):
        return "Migration mint, pool or venue mismatch"
    if not fresh(c.migration_at, now, MIGRATION_TTL):
        return "Migration check expired"
    return ""


def dev_complete(c: Candidate, now: float) -> bool:
    return (bool(c.creator) and count(c.dev_rugs) and count(c.dev_dumps)
            and c.mint_disabled is True and c.freeze_disabled is True
            and count(c.dev_prior_launches, 1) and fresh(c.dev_at, now, MAX_AGE))


def social_complete(c: Candidate, now: float, source: str) -> bool:
    mentions = getattr(c, source + "_mentions")
    authors = getattr(c, source + "_independent")
    return (count(mentions) and count(authors, 0, mentions)
            and number(getattr(c, source + "_velocity_pct"), -100)
            and number(getattr(c, source + "_bot_pct"), 0, 100)
            and fresh(getattr(c, source + "_at"), now, MAX_AGE))


def volume_complete(c: Candidate, now: float) -> bool:
    return (fresh(c.observed_at, now, MAX_AGE) and fresh(c.flow_at, now, MAX_AGE)
            and count(c.flow_wallets, 1) and count(c.buys_5m) and count(c.sells_5m)
            and number(c.buy_share_pct, 0, 100) and number(c.wash_pct, 0, 100)
            and count(c.volume_windows, 3, 11) and number(c.volume_5m)
            and number(c.volume_median_5m, 1e-12))


def quote_problem(c: Candidate, p: Plan, now: float) -> str:
    """Two legs in one pool. Never reuse quotes after a size or route change."""
    if c.quote_full is not True or c.quote_status != "verified":
        return (c.quote_status if c.quote_status and c.quote_status != "verified"
                else "Missing full entry and exit quotes")
    if (not c.pair or not c.mint or c.quote_pool != c.pair or c.quote_mint_in_scope != c.mint):
        return "Token or pool differs from the quote"
    if not fresh(c.quote_at, now, QUOTE_TTL):
        return "Entry quote expired or missing"
    if not fresh(c.exit_quote_at, now, QUOTE_TTL):
        return "Exit quote expired or missing"
    if not 0 <= c.exit_quote_at - c.quote_at <= 12:
        return "Entry and exit quotes do not belong to one check"
    if not all(count(x, 1, 2**64 - 1) for x in
               (c.entry_quote_raw, c.tokens_quote_raw, c.return_quote_raw)):
        return "Missing quantity for a full sale"
    if (not number(p.amount, 1e-6) or Decimal(str(p.amount)) * 1_000_000 != c.entry_quote_raw):
        return "Quoted size changed"
    if not number(c.impact_pct, 0, 100):
        return "Unknown price impact"
    if c.quote_usdc_price is not None and not number(c.quote_usdc_price, .995, 1.005):
        return "Invalid USDC price for this quote"
    return ""


def impact_text(impact: float | Decimal) -> str:
    """Do not round a failed impact check down to the permitted boundary."""
    shown = f"{impact:.2f}" if round(impact, 2) > MAX_SLIPPAGE_PCT else str(impact)
    return f"Impact {shown}% exceeds the {MAX_SLIPPAGE_PCT:g}% cap"


def quoted_costs(c: Candidate, p: Plan) -> tuple[Decimal, Decimal, Decimal]:
    """Debit, minimum proceeds after network costs, and fees for a validated quote."""
    # Compare in millionths of a dollar. Like live.admission.check_debit, a
    # bound rate can raise the debit or lower the proceeds, never the reverse.
    # Generic quotes have no bound conversion and retain their par estimate.
    with localcontext(prec=96):
        par = Decimal(1)
        rate = par if c.quote_usdc_price is None else Decimal(str(c.quote_usdc_price))
        debit = Decimal(c.entry_quote_raw) * max(par, rate)
        proceeds = Decimal(c.return_quote_raw) * min(par, rate)
        fees = 2 * Decimal(str(p.gas_usd)) * 1_000_000
        return debit, proceeds - fees, fees


def route_risk(c: Candidate, p: Plan, now: float) -> str:
    """Minimum outputs already include DEX charges. Subtract network cost once per leg."""
    issue = quote_problem(c, p, now)
    if issue:
        return issue
    if c.impact_pct > MAX_SLIPPAGE_PCT:
        return impact_text(c.impact_pct)
    if not number(p.gas_usd, 0, .10):
        return "Unknown network fee"
    with localcontext(prec=96):
        debit, net, _ = quoted_costs(c, p)
        if net < debit * Decimal(".95"):
            return "Entry and immediate exit could cost over 5% before rent"
    return ""
