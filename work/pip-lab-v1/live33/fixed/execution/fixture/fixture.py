"""Inert input fixture for the direct USDC reference screen. No quote, authority or client."""
from decimal import Decimal
from math import isfinite

from core.models import Candidate
from data.reference_rate import Stamp, capture
from live.tokens import TOKEN_PROGRAM, USDC
from solders.pubkey import Pubkey
from tests.test_migration import MINT, USDC_POOL


def build(now, tick_ns, position=1):
    """Return one synthetic candidate and same-cycle reference proof at supplied clocks."""
    if (type(now) not in (int, float) or not 4 <= now <= 253402300799 or not isfinite(now)
            or type(tick_ns) is not int or not 0 <= tick_ns < 2**64
            or type(position) is not int or not 0 < position < 2**53):
        raise ValueError("invalid fixture clock or cycle")
    candidate = Candidate(
        mint=MINT, symbol="FIXTURE", pair=USDC_POOL, dex_id="pumpswap", quote_mint=USDC,
        source="live", observed_at=now-2, age_minutes=30, price=1., liquidity_usd=40_000.,
        closes=(.95,.96,.97,.98,.99,1.), change_5m=2.,
        mint_disabled=True, freeze_disabled=True, contract_safe=True,
        mint_check="verified", token_program=TOKEN_PROGRAM, mint_decimals=6,
        audit_at=now-1, top10_pct=25., largest_pct=4., lp_locked_pct=100.,
        migration_verified=True, migration_at=now-1, migration_mint=MINT,
        migration_pool=USDC_POOL, migration_source="Solana finalized · PumpSwap",
        migration_status="completed curve and active canonical pool",
        creator=str(Pubkey.from_bytes(bytes([178])*32)), seller_wallets=1,
        sale_at=now-1, flow_at=now-.25, macro_at=now-.25, btc_change_pct=.5,
        sol_change_pct=1., volatility_pct=4., quote_check="Jupiter USD 1",
        notes=("Synthetic local control only",))
    proof = capture(candidate, cycle=position, slot=5000, block=5000, raw_usdc=Decimal("1"),
                    mint_clock=Stamp(now,tick_ns,0,0.), price_clock=Stamp(now,tick_ns,0,0.))
    if proof is None:
        raise ValueError("invalid fixture proof")
    return candidate, proof
