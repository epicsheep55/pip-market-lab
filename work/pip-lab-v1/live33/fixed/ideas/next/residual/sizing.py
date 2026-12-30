"""Synthetic plan amounts only. No portfolio, votes, route or account access."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[3] / "operator" / "trial02"
INPUTS = ("agents/trade.py", "agents/common.py", "agents/proof.py", "core/limits.py",
          "core/models.py", "live/watch.py", "core/portfolio.py")


def check():
    sys.path.insert(0, str(STAGE))
    try:
        from agents.trade import plan_and_limits
        from core.limits import BALANCE, BUDGET
        from core.models import Candidate
    finally:
        sys.path.pop(0)
    for name in INPUTS[:5]:
        module = sys.modules[name[:-3].replace("/", ".")]
        assert Path(module.__file__).resolve() == STAGE / name

    # The synthetic balance profile must retain the staged metadata budget even
    # though initial capital and present equity are each exactly eight dollars.
    base = dict(risk_mode=BALANCE, capital_exact="8.00", capital=8., funded=True,
                budget=float(BUDGET), halt_policy="no_pause", equity=8., cash=8.)
    viewed = dict(base, equity=float(BUDGET), cash=float(BUDGET), reference_only=True)
    tiers = ((30000, 3, 5., 400000, 500000),
             (50000, 3, 5., 600000, 750000),
             (100000, 3, 5., 800000, 800000),
             (100000, 2, 5., 600000, 750000),
             (100000, 3, 13., 400000, 500000))

    def raw(candidate, settings):
        plan, limits = plan_and_limits(candidate, settings)
        assert limits.mode == BALANCE
        assert (limits.min_entry, limits.max_entry) == (Decimal(".40"), Decimal(".80"))
        atoms = Decimal(str(plan.amount)) * 1_000_000
        assert atoms == int(atoms)
        return int(atoms)

    rows = []
    for depth, count, volatility, expected, displayed in tiers:
        token = Candidate(mint="synthetic", symbol="TEST", price=1., observed_at=1000,
                          liquidity_usd=depth, whale_wallets=count, btc_change_pct=0.,
                          sol_change_pct=0., volatility_pct=volatility)
        actual = raw(token, base)
        assert actual == expected and actual != 500000
        for cash in (.80, .81, 1., 7.99, 8.):
            assert raw(token, dict(base, cash=cash)) == actual
        preview = raw(token, viewed)
        assert preview == displayed
        rows.append([depth, count, volatility, actual, preview])
    assert {r[3] for r in rows} == {400000, 600000, 800000}

    # A different, cash-constrained state can round to 50 cents. It is not
    # available in the stipulated cash range for the $8 example.
    edges = []
    for depth in (50000, 100000):
        token = Candidate(mint="synthetic", symbol="TEST", price=1., observed_at=1000,
                          liquidity_usd=depth, whale_wallets=3, btc_change_pct=0.,
                          sol_change_pct=0., volatility_pct=5.)
        for cash, expected in [(.499999, 490000), (.50, 500000), (.509999, 500000), (.51, 510000)]:
            amount = raw(token, dict(base, cash=cash))
            assert amount == expected
            edges.append([depth, str(cash), amount])
    return {"profile": "balance_no_pause", "capital_exact": "8.00",
            "min_max_raw": [400000, 800000], "reference_budget_usd": str(BUDGET),
            "columns": ["liquidity", "whale_wallets", "volatility_pct",
                        "equity_8_cash_8_raw", "reference_10_retaining_profile_raw"],
            "plans": rows, "matches_at_8_with_cash_at_least_80_cents": 0,
            "cash_edge_columns": ["liquidity", "cash_usd", "raw"],
            "cash_edges_outside_case": edges,
            "sha256": {name: sha256((STAGE/name).read_bytes()).hexdigest() for name in INPUTS}}


if __name__ == "__main__":
    result = check()
    if result != json.loads((HERE / "Sizing.json").read_bytes()):
        raise SystemExit("Sizing evidence changed")
    print("PASS", result["plans"], "8 clipping checks")
