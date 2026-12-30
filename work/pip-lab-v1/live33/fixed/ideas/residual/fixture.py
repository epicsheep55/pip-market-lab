"""Artificial reference snapshots with trial02's original plan and context types."""
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import sys

STAGE = Path(__file__).resolve().parents[3] / "operator" / "trial02"
sys.path.insert(0, str(STAGE))
try:
    from agents.common import Context
    from agents.trade import make_plan, plan_and_limits
    from core.limits import BALANCE, BUDGET, FIXED
    from core.models import Candidate
finally:
    sys.path.pop(0)
for name in ("agents.common", "agents.proof", "agents.trade", "core.limits", "core.models"):
    if not Path(sys.modules[name].__file__).resolve().is_relative_to(STAGE):
        raise ImportError("Expected trial02 " + name)


def reference(capital=None):
    """Model only the budget substitution and retained profile. No live state."""
    view = dict(connected=False, armed=False, authorized=False, pending=False,
                reference_only=True, positions=[], halt_until=0, stale=[],
                equity=float(BUDGET), cash=float(BUDGET), budget=float(BUDGET),
                risk_mode=FIXED, funded=False)
    if capital is not None:
        view.update(risk_mode=BALANCE, funded=True, capital=float(capital),
                    capital_exact=str(capital), halt_policy="no_pause")
    return view


def fixture(*, quoted=False, returned=None, liquidity=100000.0, whales=3,
            calm=True, capital=None, now=1000, **changes):
    """Context with a real reference plan. returned is a synthetic USDC atom count."""
    if returned is not None and not quoted:
        raise ValueError("A return requires quoted=True")
    view = reference(capital)
    c = Candidate(mint="synthetic-mint", pair="synthetic-pool", symbol="TEST",
                  source="live", price=1.0, observed_at=now-10, audit_at=now-10,
                  age_minutes=20, liquidity_usd=liquidity, whale_wallets=whales,
                  contract_safe=True, mint_disabled=True, freeze_disabled=True,
                  largest_pct=4.0, top10_pct=25.0, lp_locked_pct=100.0,
                  dev_rugs=0, dev_dumps=0, creator="synthetic-creator",
                  seller_wallets=1, sale_at=now-15, flow_at=now-10,
                  migration_verified=True, migration_at=now-10, dex_id="pumpswap",
                  migration_source="fixture", migration_pool="synthetic-pool",
                  migration_mint="synthetic-mint", macro_at=now-10,
                  btc_change_pct=0.0, sol_change_pct=0.0,
                  volatility_pct=5.0 if calm else 13.0, mint_decimals=6)
    base = replace(c, **changes)
    before = make_plan(base, view)
    if quoted:
        raw = int(Decimal(str(before.amount)) * 1_000_000)
        quote = dict(quote_full=True, quote_status="verified", quote_at=now-7,
                     exit_quote_at=now-1, entry_quote_raw=raw, tokens_quote_raw=raw,
                     return_quote_raw=raw if returned is None else returned,
                     quote_pool=base.pair, quote_mint_in_scope=base.mint,
                     impact_pct=0.0, quote_usdc_price=1.0)
        base = replace(c, **(quote | changes))
    plan, bounds = plan_and_limits(base, view)
    assert plan == before
    return Context(token=base, plan=plan, now=now, equity=view["equity"], cash=view["cash"],
                   positions=len(view["positions"]), reference_only=view["reference_only"],
                   halted=bool(view["halt_until"]), stale=bool(view["stale"]), limits=bounds)
