"""Profile validation and raw-target comparisons, with no ballots or quote calls."""
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[3] / "operator" / "trial02"
PRIOR = HERE.parents[1] / "next" / "residual" / "Sizing.json"
PRIOR_PIN = "84c999819f944f43a0179892e2bdd8c4cfba9fbd56b6a39883f3234f66e90b46"


def check():
    raw_prior = PRIOR.read_bytes()
    assert sha256(raw_prior).hexdigest() == PRIOR_PIN
    prior = json.loads(raw_prior)
    paths = ["core/limits.py", "core/models.py", "agents/trade.py", "agents/proof.py",
             "agents/common.py", "agents/risk.py", "live/watch.py", "data/entry_quotes.py"]
    sources = {k: (STAGE / k).read_bytes() for k in paths}
    hashes = {k: sha256(v).hexdigest() for k, v in sources.items()}
    assert all(hashes[k] == prior["sha256"][k] for k in paths if k in prior["sha256"])
    before = set(sys.modules)
    sys.path.insert(0, str(STAGE))
    try:
        from agents.common import number
        from agents.trade import plan_and_limits, _in_range
        from core.models import Candidate
        from core.limits import BALANCE, FIXED, MAX_ENTRY
    finally:
        sys.path.pop(0)
    for name in paths[:5]:
        assert Path(sys.modules[name[:-3].replace("/", ".")].__file__).resolve() == STAGE / name
    # Source checks only. The quote reader, watch and risk code are never imported.
    lines = sources["data/entry_quotes.py"].decode().splitlines()
    assert "not isinstance(plan, Plan) or type(plan.amount) not in (float, int)" in lines[387]
    assert "not 0 < plan.amount <= float(MAX_ENTRY)" in lines[388]
    assert "Decimal(str(plan.amount)) * 1_000_000" in lines[390]
    assert "units != int(units)" in lines[391]
    assert "number(ctx.equity, float(ctx.limits.floor))" in sources["agents/risk.py"].decode().splitlines()[67]
    assert "number(data.get(\"capital\"), float(FLOOR), float(BUDGET))" in sources["live/watch.py"].decode().splitlines()[19]
    assert MAX_ENTRY == D("1.00")
    fixed = dict(risk_mode=FIXED, equity=8., cash=7.40)
    balance = dict(fixed, risk_mode=BALANCE, capital_exact="8.00", capital=8.,
                   funded=True, budget=10., halt_policy="no_pause")

    def token(depth):
        return Candidate(mint="synthetic", symbol="TEST", price=1., observed_at=1000,
                         liquidity_usd=depth, whale_wallets=3, btc_change_pct=0.,
                         sol_change_pct=0., volatility_pct=5.)

    # Only parse numeric predicates from the staged planner. A positive result
    # here does not imply market validity, a quote or a decision.
    def describe(view, depth):
        plan, limits = plan_and_limits(token(depth), view)
        atoms = D(str(plan.amount)) * 1_000_000
        assert type(plan.amount) in (int, float) and 0 < plan.amount <= float(MAX_ENTRY)
        assert atoms == int(atoms)
        return (int(atoms), _in_range(plan.amount, limits.min_entry, limits.max_entry),
                number(view["equity"], float(limits.floor)),
                min(limits.max_entry, D(str(view["cash"])), D(str(view["equity"])) / 10))

    rows = []
    for depth, _, _, prior_full, prior_screen in prior["plans"][:3]:
        b = describe(balance, depth)
        f = describe(fixed, depth)
        assert b == (prior_full, True, True, D(".80"))
        assert f == (max(500000, prior_full), True, False, D(".80"))
        rows.append([depth, b[0], f[0], prior_screen])
    assert [r[1] for r in rows] == [400000, 600000, 800000]
    assert [r[2] for r in rows] == [500000, 600000, 800000]
    assert [r[3] for r in rows] == [500000, 750000, 800000]
    assert describe(dict(equity=8., cash=7.40), 30000) == describe(fixed, 30000)
    assert describe(dict(fixed, equity=8.49), 30000)[:3] == (500000, True, False)
    assert describe(dict(fixed, equity=8.50), 30000)[:3] == (500000, True, True)
    assert describe(dict(balance, cash=.39), 30000)[:3] == (390000, False, True)
    assert describe(dict(fixed, cash=.49), 30000)[:3] == (490000, False, False)
    # FIXED ignores these funded fields in limits_for. Watch validity has
    # an additional fixed-capital requirement at live/watch.py:18-20.
    fixed_low = dict(fixed, capital=8., funded=True, budget=10.)
    assert describe(fixed_low, 30000) == describe(fixed, 30000)
    assert not number(fixed_low["capital"], 8.50, 10.)

    malformed = {
        "fixed_no_pause": dict(fixed, halt_policy="no_pause"),
        "mode_unknown": dict(balance, risk_mode="balance"),
        "mode_omitted_with_no_pause": {k:v for k,v in balance.items() if k != "risk_mode"},
        "wrong_budget": dict(balance, budget=8.),
        "not_funded": dict(balance, funded=False),
        "integer_flag": dict(balance, funded=1),
        "missing_exact": {k:v for k,v in balance.items() if k != "capital_exact"},
        "numeric_exact": dict(balance, capital_exact=8.),
        "invalid_text": dict(balance, capital_exact="08.00"),
        "capital_mismatch": dict(balance, capital=8.20),
        "balance_halted": dict(balance, halt_until=1),
        "balance_conflict": dict(balance, halt_policy="freeze_all"),
        "protective_stops": dict(balance, protective_stops_active=True),
    }
    rejected = {}
    for label, settings in malformed.items():
        try:
            plan_and_limits(token(30000), settings)
        except ValueError as exc:
            rejected[label] = str(exc)
        else:
            raise AssertionError(label)
    assert rejected["capital_mismatch"] == "First funding amount does not match"
    assert rejected["fixed_no_pause"] == "Conflicting account controls"
    assert rejected["wrong_budget"] == "Missing or conflicting balance profile"
    assert not any(x in ("agents.risk", "core.voting_engine", "core.portfolio", "data.entry_quotes")
                   or x == "live" or x.startswith("live.") for x in set(sys.modules)-before)
    return {"prior_sha256": PRIOR_PIN, "staged_sha256": hashes,
            "cash": "7.40", "equity": "8.00", "cap": "0.80",
            "columns": ["depth", "balance_raw", "fixed_raw", "retained_10_screen_raw_from_prior"],
            "plans": rows, "floor_amounts_usd": {"fixed": "8.50", "balance": "0"},
            "equity_clears_floor": {"fixed": False, "balance": True},
            "nominal_precision_pass_raw": [r[1] for r in rows],
            "rejected_metadata": rejected}


if __name__ == "__main__":
    result = check()
    if result != json.loads((HERE / "Profile.json").read_bytes()):
        raise SystemExit("Profile evidence changed")
    print("PASS", result["plans"], len(result["rejected_metadata"]), "metadata rejections")
