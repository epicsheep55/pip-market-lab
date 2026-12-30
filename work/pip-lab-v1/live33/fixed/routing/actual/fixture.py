"""Pure invented vectors for an already isolated trial03 test process. No client or guard."""
from decimal import Decimal
from math import isfinite

from solders.pubkey import Pubkey
from agents.trade import plan_and_limits
from core.models import Candidate
from data.migration import _pump_pool
from data.reference_rate import Stamp, capture, reference_usdc
from live.tokens import TOKEN_PROGRAM, USDC


def case(units, *, now, tick_ns, cycle=17):
    """A matched BALANCE vector, never evidence of a market, wallet or active session."""
    if (type(units) is not int or units not in (400000,600000)
            or type(now) not in (int,float) or not 2 <= now < 253402300800 or not isfinite(now)
            or type(tick_ns) is not int or not 0 <= tick_ns < 2**64
            or type(cycle) is not int or not 0 < cycle < 2**53):
        return None
    book = dict(mode="live",execution="real",risk_mode="balance_no_pause",cash=7.40,equity=8.,
                budget=10.,capital=8.,capital_exact="8.00",halt_policy="no_pause",
                connected=False,armed=False,authorized=False,pending=False,funded=True,
                stale=[],reference_only=True,positions=[],halt_until=0,protective_stops_active=False)
    mint = Pubkey.from_bytes(bytes([147])*32)
    pool = str(_pump_pool(mint,Pubkey.from_string(USDC))[1])
    t = float(now)-1
    c = Candidate(str(mint),"LAB",1.,t,source="live",pair=pool,quote_mint=USDC,dex_id="pumpswap",
        token_program=TOKEN_PROGRAM,mint_decimals=6,mint_check="verified",contract_safe=True,
        migration_verified=True,migration_at=t,migration_mint=str(mint),migration_pool=pool,
        migration_source="Solana finalized · PumpSwap",audit_at=t,macro_at=t,
        liquidity_usd=49000. if units==400000 else 51000.,whale_wallets=None,
        mint_disabled=True,freeze_disabled=True,age_minutes=20.,top10_pct=30.,largest_pct=5.,
        lp_locked_pct=100.,dev_rugs=0,dev_dumps=0,btc_change_pct=0.,sol_change_pct=0.,
        volatility_pct=1.,creator="fixture",seller_wallets=1,flow_at=t,sale_at=t)
    plan, limits = plan_and_limits(c,book)
    stamp = Stamp(float(now),tick_ns,0,0.)
    proof = capture(c,cycle=cycle,slot=5000,block=4990,raw_usdc=Decimal(1),
                    price_clock=stamp,mint_clock=stamp)
    if (Decimal(str(plan.amount))*1000000 != units or limits.mode != "balance_no_pause"
            or Decimal(str(plan.amount))+Decimal(str(plan.gas_usd)) > limits.max_entry
            or reference_usdc(c,proof,cycle=cycle,now=now,tick_ns=tick_ns) != 1.):
        return None
    return dict(candidate=c,book=book,plan=plan,units=units,cycle=cycle,proof=proof,
                synthetic=True,authority=False)
