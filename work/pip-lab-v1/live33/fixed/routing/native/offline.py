"""Load only inert, pinned fixture definitions. The returned assessor has no I/O."""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Context, Decimal, localcontext, ROUND_DOWN, ROUND_CEILING
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as NS
import re


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
TRIAL = FIXED / "operator/trial01"


def _engine(api, size, rate):
    # Reuse only the checked definition extractor. No reader or market connection is loaded.
    project = run_path(str(HERE.parent / "control/prices.py"))["bodies"]
    source = run_path(str(HERE.parent / "eight/barriers/sizes.py"))["PINS"]
    g = dict(__name__="__main__", Mapping=Mapping, dataclass=dataclass,
             Decimal=Decimal, localcontext=localcontext, ROUND_DOWN=ROUND_DOWN,
             ROUND_CEILING=ROUND_CEILING, re=re, Plan=api.Plan, Candidate=api.Candidate)
    for path, names in (
        ("core/limits.py", "FIXED BALANCE BUDGET FLOOR MIN_ENTRY MAX_ENTRY Limits _FIXED "
                           "_CAPITAL balance_limits limits_for"),
        ("core/models.py", "MAX_AGE GAS_USD SWAP_FEE_PCT MAX_SLIPPAGE_PCT"),
        ("agents/common.py", "number fresh"),
        ("agents/trade.py", "plan_and_limits"),
        ("agents/proof.py", "count recent_sale QUOTE_TTL quote_problem quoted_costs "
                            "route_risk impact_text"),
        ("agents/risk.py", "MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE rug_issues"),
    ):
        if sha256((TRIAL / path).read_bytes()).hexdigest() != source[path]:
            raise ValueError("frozen definition changed")
        exec(project(TRIAL / path, names), g)

    def native_plan(c, profile):
        # This local mapping has no session, identity or authority. 'funded' is the
        # arithmetic planner's required synthetic hypothesis for BALANCE metadata.
        book = dict(budget=float(g["BUDGET"]), risk_mode=profile["risk_mode"], funded=True,
                    capital_exact=profile["capital_exact"], capital=float(profile["capital_exact"]),
                    equity=profile["equity_micro_usd"]/1_000_000,
                    cash=profile["cash_micro_usd"]/1_000_000, reference_only=True,
                    connected=False, authorized=False, armed=False, pending=False,
                    protective_stops_active=False, halt_until=0, halt_policy="no_pause")
        return g["plan_and_limits"](c, book)

    return NS(reader=api, native_plan=native_plan, reference_usdc=rate["reference_usdc"],
              size_case=size["size_case"], **{key:g[key] for key in
              ("recent_sale", "rug_issues", "quote_problem", "quoted_costs", "route_risk")})


def _load():
    if (sha256((HERE.parent / "eight/sizing.py").read_bytes()).hexdigest()
            != "bd6a13418902f4a56ff8a4388e7ec488bab4f27359e62f65e87ab86dcc54420f"
            or sha256((TRIAL / "data/reference_rate.py").read_bytes()).hexdigest()
            != "37c09ff4f18595e576ad2f1419bc95fb6af028cb4388d853d9a9ceeda8697db4"):
        raise ValueError("synthetic profile or reference proof changed")
    size = run_path(str(HERE.parent / "eight/sizing.py"))
    rate = run_path(str(TRIAL / "data/reference_rate.py"))
    market = run_path(str(HERE / "barriers/build.py"))
    engine = _engine(market["parser"](), size, rate)
    bodies = market["fixtures"]()
    c = replace(bodies["candidate"], audit_at=999., macro_at=999., mint_disabled=True,
                freeze_disabled=True, age_minutes=20., top10_pct=30., largest_pct=5.,
                lp_locked_pct=100., dev_rugs=0, dev_dumps=0, creator="synthetic",
                seller_wallets=1, flow_at=999., sale_at=999.)
    profile, cycle = size["synthetic_profile"](), 17
    plan, _ = engine.native_plan(c, profile)
    stamp = rate["Stamp"](1000., 1_000_000_000, 0, 0.)
    proof = rate["capture"](c, cycle=cycle, slot=5000, block=4990, raw_usdc=Decimal("1"),
                            price_clock=stamp, mint_clock=stamp)
    clocks = ((1000., 1_000_000_000), (1000., 1_000_000_000), (1000.1, 1_100_000_000),
              (1002.1, 3_100_000_000), (1002.2, 3_200_000_000), (1002.3, 3_300_000_000))
    sample = dict(profile=profile, candidate=c, plan=plan, cycle=cycle, proof=proof,
                  entry=bodies["entry"], reverse=bodies["exit"], point=bodies["point"],
                  clocks=clocks)
    return run_path(str(HERE / "adapter.py"))["_bind"](engine, sample), sample


def load_fixture():
    """Return assess(**kwargs), kwargs. New independent inputs on each call."""
    with localcontext(Context(prec=96)):
        return _load()
