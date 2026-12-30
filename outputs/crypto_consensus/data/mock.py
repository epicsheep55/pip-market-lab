"""Deterministic artificial prices used only in tests, demos and labelled previews."""
from __future__ import annotations

from dataclasses import replace

from core.models import Batch, Candidate


def fictional_quote(token: Candidate, amount: float) -> Candidate:
    """Create deterministic order evidence in tests and offline replay only."""
    raw = round(amount * 1_000_000)
    return replace(token, quote_at=token.observed_at, exit_quote_at=token.observed_at,
                   entry_quote_raw=raw, tokens_quote_raw=raw, return_quote_raw=raw * 995 // 1000,
                   quote_mint_in_scope=token.mint, quote_pool=token.pair,
                   impact_pct=.1, quote_status="verified", quote_full=True)


def strong(now: float, *, ticket=None, **changes) -> Candidate:
    from agents.trade import make_plan
    base = Candidate(
        "demo-river", "RIVER", 1.0, now, source="mock", pair="pool-river",
        age_minutes=60, liquidity_usd=120000, volume_5m=18000, volume_1h=84000,
        buys_5m=113, sells_5m=79, change_5m=5.5, change_1h=12.0,
        closes=(.94, .95, .965, .98, .985, .99),
        mint_disabled=True, freeze_disabled=True, top10_pct=28.0, largest_pct=5.5,
        contract_safe=True, lp_locked_pct=100, creator="demo-founder",
        whale_net_usd=3800, whale_wallets=5, dev_rugs=0, dev_dumps=0,
        social_mentions=30, social_velocity_pct=65, bot_pct=10, wash_pct=11, buy_share_pct=61,
        btc_change_pct=1.2, sol_change_pct=2.1, volatility_pct=5.5,
        audit_at=now, macro_at=now, notes=("Fictional test data",),
        dev_at=now, dev_prior_launches=2, dev_status="Fictional history",
        whale_dominance_pct=30, flow_wallets=75, seller_wallets=16, flow_at=now, sale_at=now,
        volume_median_5m=8000, volume_windows=4, volume_status="Four fictional windows",
        x_at=now, x_mentions=20, x_velocity_pct=65, x_bot_pct=10, x_independent=18,
        x_earliest_at=now-480, x_claims=3, x_opinions=15, x_unclear=0,
        tg_at=now, tg_mentions=20, tg_velocity_pct=55, tg_bot_pct=10, tg_independent=17,
        tg_forwarded=1, tg_x_copies=2, dex_id="pumpswap",
        migration_verified=True, migration_at=now, migration_source="Fictional migration",
        migration_mint=changes.get("mint", "demo-river"), migration_pool=changes.get("pair", "pool-river"))
    # Bind the test route to this fixture. Overrides can deliberately corrupt any piece.
    probe = replace(base, **changes)
    if ticket is None:
        ticket = make_plan(probe, {"equity": 10, "cash": 10}).amount
    return replace(fictional_quote(probe, ticket), **changes)


def demo_batch(index: int, now: float) -> Batch:
    # Repeat network costs apply to the final quarter-size profit tier.
    prices = (1.0, 1.25, 1.60, 1.28)
    price = prices[index % len(prices)]
    primary = strong(now, price=price, closes=tuple(price * p for p in (.95, .97, .99)))
    rug = strong(now, symbol="EMBER", mint="demo-ember", pair="pool-ember",
                 mint_disabled=False, dev_dumps=1)
    thin = strong(now, symbol="WISP", mint="demo-wisp", pair="pool-wisp",
                  liquidity_usd=2400, lp_locked_pct=0)
    tokens = [primary, rug, thin]
    return Batch(tokens, {c.mint: c.price for c in tokens},
                 {"Offline": "3 fictional tokens, deterministic replay"}, now, source="mock")
