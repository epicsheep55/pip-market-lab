"""Planner and proof predicates only. No voter calls or non-reference tally."""
from decimal import Decimal, localcontext
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path
import sys


def check():
    study = run_path(str(Path(__file__).with_name("check.py")))
    view, _ = study["audit_source"]()
    require = study["require"]
    sys.path.insert(0, str(study["LAB"]))
    try:
        from agents.market import ENTRY_READY, entry_signal
        from agents.proof import quote_problem, migration_problem, recent_sale, route_risk
        from agents.risk import rug_issues
        from agents.trade import plan_and_limits, estimated_round_trip_ok, _round_trip_gap
        from core.models import Candidate
    finally:
        sys.path.pop(0)
    for name in ("agents.market", "agents.proof", "agents.risk", "agents.trade", "core.models"):
        require(Path(sys.modules[name].__file__).resolve().is_relative_to(study["LAB"]), name)
    c = Candidate(mint="synthetic", pair="pool", symbol="TEST", source="live",
                  price=1., observed_at=990., liquidity_usd=75000., age_minutes=30.,
                  volume_5m=2000., buys_5m=15, sells_5m=10, change_5m=2., closes=(.97,.98,1.),
                  dex_id="pumpswap", mint_decimals=6, contract_safe=True, mint_disabled=True,
                  freeze_disabled=True, lp_locked_pct=100., top10_pct=25., largest_pct=4.,
                  audit_at=991., creator="synthetic creator", migration_verified=True,
                  migration_at=992., migration_mint="synthetic", migration_pool="pool",
                  migration_source="synthetic", btc_change_pct=0., sol_change_pct=0.,
                  volatility_pct=5., macro_at=993., sale_at=988., flow_at=994., seller_wallets=3,
                  entry_quote_raw=750000, tokens_quote_raw=744375, return_quote_raw=752500,
                  quote_at=996., exit_quote_at=998., quote_usdc_price=1., impact_pct=0.,
                  quote_pool="pool", quote_mint_in_scope="synthetic", quote_full=True,
                  quote_status="verified")
    require(all(getattr(c, k) is None for k in study["NEEDS"]), "extra proofs")
    require(not rug_issues(c,1000) and recent_sale(c,1000) and not migration_problem(c,1000)
            and entry_signal(c)[0] == ENTRY_READY, "missing premise")
    require(all(view[k] is False for k in ("armed","connected","authorized","pending","funded")),
            "disconnected inputs only")
    result = {}
    for mode, gas in (("fixed",20000), ("artificial_mark",3000)):
        settings = dict(view, reference_only=False)
        if mode == "artificial_mark":
            settings["sol_price"] = 60.
        plan, limits = plan_and_limits(c, settings)
        require(plan.amount == .75 and plan.fee_pct == .30 and plan.slippage_pct == .102
                and F(str(plan.gas_usd)) * 1000000 == gas, "plan changed")
        require(not quote_problem(c, plan, 1000) and not route_risk(c, plan, 1000), "route")
        # One .30% fee and .102% slip in each direction in the independent estimate.
        recovery = (750000 - gas) * (F(997,1000) * F(99898,100000))**2 - gas
        gap = (750000 - recovery) / 7500
        require(abs(F(_round_trip_gap(plan)) - gap) < F(1,10**50)
                and estimated_round_trip_ok(plan) is (recovery >= 712500), "estimate mismatch")
        require(limits.min_entry <= Decimal(".75") <= limits.max_entry
                and settings["cash"] >= .75 and settings["equity"] >= 7.5
                and not any(settings[k] for k in ("positions", "halt_until", "stale")), "sizing")
        with localcontext() as ctx:
            ctx.prec = 30
            result[mode] = dict(allowance_micro=gas, quoted_net_micro=752500 - 2 * gas,
                               estimate_recovery_micro=str(Decimal(recovery.numerator) / recovery.denominator),
                               estimated_loss_pct=str(Decimal(gap.numerator) / gap.denominator),
                               estimate_pass=recovery >= 712500)
    return result


if __name__ == "__main__":
    print(check())
