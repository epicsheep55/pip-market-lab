"""Independent reconstruction of amount and classification collisions, synthetic inputs only."""
from __future__ import annotations

import ast
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN, localcontext
from pathlib import Path
import math
import re
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2]
SOURCE = FIXED / "operator/trial01"


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def source():
    e = dict(__name__="__main__", Mapping=Mapping, dataclass=dataclass, replace=replace,
             Decimal=Decimal, ROUND_CEILING=ROUND_CEILING, ROUND_DOWN=ROUND_DOWN,
             localcontext=localcontext, re=re, math=math, _default=lambda _: "off")

    def load(path, names):
        keep = set(names.split())
        nodes = []
        for node in ast.parse(path.read_bytes()).body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                name = node.name
            elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
            else:
                continue
            if name in keep:
                require(not any(isinstance(t, (ast.Import, ast.ImportFrom, ast.Await))
                                for t in ast.walk(node)), "unexpected import or I/O")
                nodes.append(node)
        require(len(nodes) == len(keep), ("selected source changed", path.name))
        exec(compile(ast.Module(nodes, []), str(path), "exec"), e)

    load(SOURCE / "core/limits.py", "FIXED BALANCE BUDGET FLOOR MIN_ENTRY MAX_ENTRY Limits _FIXED "
                                    "_CAPITAL balance_limits limits_for")
    load(SOURCE / "core/models.py", "Candidate Plan MAX_AGE GAS_USD SWAP_FEE_PCT MAX_SLIPPAGE_PCT")
    load(SOURCE / "agents/common.py", "number fresh")
    load(SOURCE / "agents/trade.py", "plan_and_limits")
    load(SOURCE / "agents/proof.py", "QUOTE_TTL MIGRATION_TTL count quote_problem quoted_costs route_risk "
                                     "social_complete volume_complete migration_problem dev_complete impact_text")
    load(SOURCE / "core/evidence_status.py", "describe")
    load(SOURCE / "core/quote_monitor.py", "_time summarize_quotes")
    load(SOURCE / "data/select_preview.py", "_number disconnected _reference")
    load(SOURCE / "data/route_preview.py", "priced")
    load(SOURCE / "data/entry_quotes.py", "clear_quote check_preview_rate")
    e["route_preview"] = SimpleNamespace(priced=e["priced"])
    load(FIXED / "validation/parity.py", "diagnostic")
    load(FIXED / "evidence50/preview.py", "pos example")
    e["out"] = lambda state, reason, *a: (state, reason)
    load(FIXED / "evidence50/revised.py", "REQUEST BODY FIELDS assess")
    return e


def check():
    e = source()
    make = e["plan_and_limits"]
    c = e["Candidate"]("test", "LAB", .02, 1000., pair="pool", mint_decimals=6,
                       btc_change_pct=0., sol_change_pct=0., volatility_pct=1., liquidity_usd=49999.)
    book = dict(risk_mode="balance_no_pause", funded=True, capital_exact="8.00", capital=8.,
                equity=8., cash=8., budget=10., halt_policy="no_pause", halt_until=0,
                mode="live", execution="real", armed=False, connected=False, authorized=False,
                pending=False, positions=[], stale=[], protective_stops_active=False,
                reference_only=True)
    p, limits = make(c, book)
    require((p.amount, limits.min_entry, limits.max_entry) == (.40, Decimal(".40"), Decimal(".80")),
            "native lower band")
    plans = [make(replace(c, liquidity_usd=depth, whale_wallets=3), book)[0].amount
             for depth in (49999., 50000., 100000.)]
    require(plans == [.40, .60, .80], "amount is not implied by capital")
    alias = "7.9999999999999999999"
    alias_plan, alias_limits = make(c, book | dict(capital_exact=alias))
    require(float(alias) == book["capital"] and Decimal(alias) != Decimal(8)
            and alias_plan.amount == .40 and alias_limits.max_entry == Decimal(".79"),
            "lossy profile was not reproduced")
    fixed, fixed_limits = make(c, dict(equity=8., cash=.4, reference_only=True))
    require(fixed.amount == .4 and fixed_limits.min_entry == Decimal(".50"), "cash cap")
    require(not e["_reference"](book, "live", True, .4)
            and e["_reference"](book, "live", True, .5), "unchanged default selector")

    # Deliberately fabricate a structurally complete row. This demonstrates
    # which downstream checks cannot authenticate a study or an actual route.
    pair = replace(c, quote_full=True, quote_status="verified", quote_at=1000., exit_quote_at=1002.1,
                   quote_pool=c.pair, quote_mint_in_scope=c.mint, impact_pct=.10,
                   entry_quote_raw=400000, tokens_quote_raw=19850000, return_quote_raw=390000,
                   quote_usdc_price=.9998)
    diagnostic = e["diagnostic"]
    require(not e["quote_problem"](pair, p, 1003.), "structural quote")
    for value in (True, 400000., "400000", 399999, 400001):
        require(e["quote_problem"](replace(pair, entry_quote_raw=value), p, 1003.), "untyped raw")
    require(diagnostic(e, "Order", pair, p, 1003., .9998) == "origin_mismatch", "bound Order")
    require(diagnostic(e, "Build", pair, p, 1003., .9998) == "same_bound_rate", "bound Build")
    require(diagnostic(e, "Build", pair, p, 1003., .9999) == "rate_changed", "rate change")
    require(diagnostic(e, "Build", pair, p, 1003., None) == "current_rate_unverified", "no rate")
    require(e["route_risk"](pair, p, 1003.), "structural evidence passed risk")
    row = e["describe"](pair, p, 1003.)
    require(row["quote_coverage"] is True, "coverage example")
    public = dict(source="live", cycle=1, at=1003., quote_at=1000., exit_quote_at=1002.1,
                  quote_status=row["quote_status"], quote_coverage=row["quote_coverage"])
    monitor = e["summarize_quotes"](dict(mode="live", paper=False, cycle=1, at=1004., scans=[public]))
    require(monitor["complete"] == 1, "coverage cannot identify origin")
    legacy = e["example"]()
    legacy["legs"][0]["units"] = 400000
    for leg in legacy["legs"]:
        leg["profile_units"] = 400000
    require(e["assess"](legacy) == ("stop", "entry_quantity"), "legacy limit")
    return dict(native_units=[int(Decimal(str(v))*1000000) for v in plans],
                same_size_false_origins=2, wrong_quantity_refusals=5,
                default_selector_refused=True, original_fifty_cent_study_refused=True,
                coverage_without_profile=True, synthetic_cost_risk_refused=True, network_requests=0)


if __name__ == "__main__":
    print(check())
