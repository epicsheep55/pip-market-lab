"""Observation, activity and microstructure votes. Missing data never scores YES."""
from __future__ import annotations

from decimal import Decimal, localcontext

from agents.common import Context, fresh, missing, number, vote
from agents.proof import (count, dev_complete, migration_problem, quote_problem,
                          social_complete, volume_complete)
from agents.risk import MIN_DEPTH, MIN_LOCKED
from core.models import MAX_AGE, MAX_SLIPPAGE_PCT, Candidate, Vote


async def scout(ctx: Context) -> Vote:
    c = ctx.token
    if not fresh(c.observed_at, ctx.now, MAX_AGE) or not number(c.volume_5m):
        return missing("SCOUT", "No fresh five-minute turnover")
    young = number(c.age_minutes, 10, 1440)
    # Compare with the other 55 minutes, avoiding counting the spike twice.
    spike = (number(c.volume_1h, c.volume_5m)
             and c.volume_5m >= 2 * (c.volume_1h - c.volume_5m) / 11)
    ok = (young or spike) and c.volume_5m >= 1000
    tag = "surge" if spike else ("new pool" if young else "no surge")
    return vote("SCOUT", ok, 78, f"{tag}, 5m volume ${c.volume_5m:,.0f}")


def accumulation_signal(c: Candidate) -> bool:
    return (count(c.whale_wallets, 3) and number(c.whale_net_usd, 750)
            and number(c.whale_dominance_pct, 0, 50) and c.whale_dominance_pct > 0)


def _measures(*checks: tuple[bool, str, str]) -> str:
    """Put misses first for narrow displays. The signal functions decide the vote."""
    misses, met = [], []
    for passed, measurement, target in checks:
        if passed:
            met.append(f"{measurement} ({target})")
        else:
            misses.append(f"{measurement} (need {target})")
    return " · ".join(misses + met)


def _reading(value: float | Decimal, low: float, high: float | None = None) -> str:
    """Never round an out-of-range reading onto a passing boundary."""
    with localcontext(prec=50):
        rounded = round(value, 2)
    if value < low <= rounded:
        return f"<{low:g}"
    if high is not None and value > high >= rounded:
        return f">{high:g}"
    if value and not rounded:
        return "<0.01" if value > 0 else ">-0.01"
    return f"{rounded:,.2f}".rstrip("0").rstrip(".")


async def whale_tracker(ctx: Context) -> Vote:
    c = ctx.token
    if (not fresh(c.flow_at, ctx.now, MAX_AGE) or not number(c.whale_net_usd, -1e20)
            or not count(c.whale_wallets) or not count(c.flow_wallets, max(1, c.whale_wallets))):
        gaps = []
        if not fresh(c.flow_at, ctx.now, MAX_AGE):
            gaps.append("fresh wallet sample")
        if not count(c.whale_wallets):
            gaps.append("large buyer count")
        if not number(c.whale_net_usd, -1e20):
            gaps.append("net USD flow")
        if not number(c.whale_dominance_pct, 0, 100):
            gaps.append("largest buyer share")
        if not count(c.flow_wallets, 1) or (count(c.whale_wallets) and c.flow_wallets < c.whale_wallets):
            gaps.append("consistent wallet count")
        return missing("WHALE_TRACKER", "Cannot verify " + ", ".join(gaps))
    buyers = (c.whale_wallets >= 3, f"Large/tracked buyers {c.whale_wallets}", "3+")
    net = (c.whale_net_usd >= 750, f"Net USD {_reading(c.whale_net_usd, 750)}", "$750+")
    if c.whale_wallets == 0 and c.whale_net_usd <= 0 and c.whale_dominance_pct is None:
        return vote("WHALE_TRACKER", False, 68,
                    _measures(buyers, net) + " · No large or tracked wallet increased its holdings")
    if not c.whale_wallets or not number(c.whale_dominance_pct, 0, 100):
        gap = "Inconsistent buyer count" if not c.whale_wallets else "Cannot verify largest buyer share"
        return missing("WHALE_TRACKER", gap + " · " + _measures(buyers, net))
    ok = accumulation_signal(c)
    share = _reading(c.whale_dominance_pct, 0, 50)
    largest = (0 < c.whale_dominance_pct <= 50, f"Largest share {share}%",
               "≤50%" if c.whale_dominance_pct else "above 0%")
    return vote("WHALE_TRACKER", ok, 68, _measures(buyers, net, largest))


async def liquidity_warden(ctx: Context) -> Vote:
    c = ctx.token
    if not number(c.lp_locked_pct, 0, 100) or not number(c.liquidity_usd):
        return missing("LIQUIDITY_WARDEN", "Pool depth or LP lock unknown")
    issue = quote_problem(c, ctx.plan, ctx.now)
    if issue:
        return missing("LIQUIDITY_WARDEN", issue)
    ok = (c.liquidity_usd >= MIN_DEPTH and c.lp_locked_pct >= MIN_LOCKED
          and number(ctx.plan.slippage_pct, 0, MAX_SLIPPAGE_PCT)
          and c.impact_pct <= MAX_SLIPPAGE_PCT)
    return vote("LIQUIDITY_WARDEN", ok, 83,
                f"${c.liquidity_usd:,.0f} depth, {c.lp_locked_pct:.1f}% locked, "
                f"{c.impact_pct:.2f}% impact, min {c.return_quote_raw / 1e6:.6f} USDC back")


async def dev_watcher(ctx: Context) -> Vote:
    if getattr(ctx, "market", None) is not None:
        from agents.strength import holders
        return holders(ctx)
    c = ctx.token
    if (number(c.dev_rugs) and c.dev_rugs > 0) or (number(c.dev_dumps) and c.dev_dumps > 0):
        return vote("DEV_WATCHER", False, 88,
                    f"Rug flags {c.dev_rugs if c.dev_rugs is not None else '?'}, sell flags {c.dev_dumps if c.dev_dumps is not None else '?'}")
    if not dev_complete(c, ctx.now):
        if c.mint_disabled is not True or c.freeze_disabled is not True:
            return missing("DEV_WATCHER", "Current mint or freeze authority is active or unknown")
        return missing("DEV_WATCHER", c.dev_status or "Incomplete or expired creator history")
    return vote("DEV_WATCHER", True, 70,
                f"Checked {c.dev_prior_launches} prior launches, no observed rug or dump flags")


def _social_vote(ctx: Context, source: str, name: str) -> Vote:
    c = ctx.token
    status = getattr(c, source + "_status")
    if not social_complete(c, ctx.now, source):
        if status in ("", "off"):
            status = "Connect an X source or export" if source == "x" else "Connect Telegram posts or export"
        elif status == "activity observed":
            status = "Incomplete or expired post evidence"
        return missing(name, status)
    authors = getattr(c, source + "_independent")
    velocity = getattr(c, source + "_velocity_pct")
    suspect = getattr(c, source + "_bot_pct")
    ok = authors >= 10 and velocity >= 25 and suspect <= 25
    detail = f"{authors} independent authors, {velocity:+.0f}% activity, {suspect:.0f}% suspect"
    if source == "tg":
        if not count(c.tg_forwarded):
            return missing(name, "Cannot distinguish original Telegram posts from forwards")
        detail += f", {c.tg_forwarded} forwarded"
        if c.tg_x_copies is None:
            if c.x_at is not None:
                return missing(name, "Cannot check shared claims against the X sample")
            detail += ", no X comparison"
        elif count(c.tg_x_copies):
            detail += f", {c.tg_x_copies} X copies excluded"
        else:
            return missing(name, "Invalid X comparison")
    elif count(c.x_claims) and count(c.x_opinions):
        detail += f", {c.x_claims} reported claims, {c.x_opinions} opinions"
    return vote(name, ok, 60, detail)


async def x_sentiment(ctx: Context) -> Vote:
    if getattr(ctx, "market", None) is not None:
        from agents.strength import strength
        return strength(ctx)
    return _social_vote(ctx, "x", "X_SENTIMENT")


async def tg_scanner(ctx: Context) -> Vote:
    if getattr(ctx, "market", None) is not None:
        from agents.strength import stability
        return stability(ctx)
    return _social_vote(ctx, "tg", "TG_SCANNER")


async def migration(ctx: Context) -> Vote:
    c = ctx.token
    issue = migration_problem(c, ctx.now)
    if issue:
        return vote("MIGRATION", False, 98 if c.migration_verified is False else 0, issue)
    return vote("MIGRATION", True, 88, f"{c.migration_source} · completed curve, same mint and active pool")


async def social_sentiment(ctx: Context) -> Vote:
    c = ctx.token
    if c.source == "live" and c.social_at is not None and not fresh(c.social_at, ctx.now, MAX_AGE):
        return missing("SOCIAL_SENTIMENT", "Expired social sample")
    if (not number(c.social_mentions) or not number(c.social_velocity_pct, -100)
            or not number(c.bot_pct, 0, 100)):
        return missing("SOCIAL_SENTIMENT", "No comparable X/Telegram sample")
    ok = c.social_mentions >= 10 and c.social_velocity_pct >= 25 and c.bot_pct <= 25
    return vote("SOCIAL_SENTIMENT", ok, 60,
                f"{c.social_mentions} mentions {c.social_velocity_pct:+.0f}%, suspect {c.bot_pct:.0f}%")


def turnover_multiple(c: Candidate) -> Decimal:
    """Ratio of validated dollar observations for ranking, voting and display."""
    # Decimal amounts like 2457.60 / 1638.40 can land just below 1.5 in
    # binary. Do not round sub-threshold observations up to compensate.
    with localcontext(prec=50):
        return Decimal(str(c.volume_5m)) / Decimal(str(c.volume_median_5m))


def volume_signal(c: Candidate) -> bool:
    """Structural, time-independent requirements shared with the quote planner."""
    if not (count(c.volume_windows, 3, 11) and number(c.volume_median_5m, 1e-12)
            and number(c.volume_5m) and count(c.buys_5m) and count(c.sells_5m)
            and count(c.flow_wallets, 10) and number(c.buy_share_pct, 52, 90)
            and number(c.wash_pct, 0, 25)):
        return False
    n = c.buys_5m + c.sells_5m
    return n >= 20 and 52*n <= 100*c.buys_5m <= 85*n and turnover_multiple(c) >= 1.5


async def volume_analyst(ctx: Context) -> Vote:
    c = ctx.token
    if not volume_complete(c, ctx.now):
        if (not number(c.volume_median_5m, 1e-12) or not count(c.volume_windows, 3, 11)):
            return missing("VOLUME_ANALYST", c.volume_status or "Waiting for three earlier 5m windows")
        gaps = []
        if not fresh(c.observed_at, ctx.now, MAX_AGE) or not number(c.volume_5m):
            gaps.append("fresh DEX volume")
        if not count(c.buys_5m) or not count(c.sells_5m):
            gaps.append("DEX buy and sell counts")
        if not fresh(c.flow_at, ctx.now, MAX_AGE) or not count(c.flow_wallets, 1):
            gaps.append("fresh wallet sample")
        if not number(c.buy_share_pct, 0, 100):
            gaps.append("USD buy share")
        if not number(c.wash_pct, 0, 100):
            gaps.append("churn")
        return missing("VOLUME_ANALYST", "Cannot verify " + ", ".join(gaps))
    multiple = turnover_multiple(c)
    ok = volume_signal(c)
    trades = c.buys_5m + c.sells_5m
    fraction = c.buys_5m / trades if trades else None
    share = _reading(100 * fraction, 52, 85) + "%" if trades else "unknown"
    # The DEX reports five-minute counts. A shorter, independently observed
    # trade sample supplies the dollar split, signers and churn.
    checks = [(False, f"{trades} DEX trades", "20+")] if trades < 20 else []
    checks.extend((
        (fraction is not None and .52 <= fraction <= .85,
         f"5m DEX buys {c.buys_5m}/{trades}, {share}" if trades else "DEX buy share unknown", "52–85%"),
        (52 <= c.buy_share_pct <= 90, f"Sample buys {_reading(c.buy_share_pct, 52, 90)}% USD", "52–90%"),
        (multiple >= 1.5, f"Volume {_reading(multiple, 1.5)}x median", "1.5x+"),
        (c.flow_wallets >= 10, f"{c.flow_wallets} wallets", "10+"),
        (c.wash_pct <= 25, f"Churn {_reading(c.wash_pct, 0, 25)}%", "≤25%"),
    ))
    return vote("VOLUME_ANALYST", ok, 70, _measures(*checks))


ENTRY_READY = "Entry trigger met"


def entry_signal(c: Candidate) -> tuple[str, str]:
    """Use the same chart check for the quote queue, the ballot and the dashboard."""
    bars = c.closes[-6:]
    if len(bars) < 3:
        return "Need recent closes", ""
    if not all(number(x, 1e-20) for x in (*bars, c.price)):
        return "Invalid price history", ""
    support = min(bars)
    momentum = (bars[-1] / bars[0] - 1) * 100
    detail = f"{len(bars)} bars {momentum:+.1f}%, support ${support:.6g}, entry ${c.price:.6g}"
    if not 0 < momentum <= 25 or not number(c.change_5m, 0, 25):
        return "Outside momentum range", detail
    if not support <= c.price <= support * 1.28:
        return "Outside support range", detail
    if c.price < sum(bars) / len(bars):
        return "Below recent average", detail
    return ENTRY_READY, detail


async def tech_setup(ctx: Context) -> Vote:
    status, detail = entry_signal(ctx.token)
    if not detail:
        return missing("TECH_SETUP", "Need three recent closes and a price")
    return vote("TECH_SETUP", status == ENTRY_READY, 66, detail)
