"""Offline plan and retained-mark invariance on artificial reference views."""
from hashlib import sha256
from pathlib import Path
from dataclasses import fields
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[2] / "operator" / "trial02"
FILES = ("core/__init__.py", "agents/__init__.py", "agents/common.py", "agents/proof.py",
         "agents/trade.py", "core/models.py", "core/limits.py", "core/pipeline.py",
         "core/voting_engine.py", "live/watch.py", "agents/registry.py", "agents/risk.py")


def check():
    before = set(sys.modules)
    api = runpy.run_path(str(HERE / "fixture.py"))
    fixture, reference = api["fixture"], api["reference"]
    from agents.proof import quote_problem
    book = reference()
    assert all(book[k] is False for k in ("connected", "authorized", "armed", "pending"))
    assert book["stale"] == book["positions"] == [] and book["reference_only"] is True
    assert book["cash"] == book["equity"] == 10.0
    cases = [
        ("half", dict(liquidity=30000), 500000, .02),
        ("half_volatile", dict(liquidity=30000, calm=False), 500000, .03),
        ("below_first", dict(liquidity=49999.99), 500000, .02),
        ("first", dict(liquidity=50000), 750000, .02),
        ("below_second", dict(liquidity=99999.99), 750000, .02),
        ("second_two", dict(liquidity=100000, whales=2), 750000, .02),
        ("second_three", dict(liquidity=100000, whales=3), 1000000, .02),
        ("volatile_deep", dict(calm=False), 500000, .03),
        ("retained", dict(capital="8.20"), 820000, .02),
    ]
    rows, unchanged = [], 0
    marks = [(100., 1.), (200., .995), (25., 1.005)]
    for name, inputs, raw, gas in cases:
        plain = fixture(**inputs)
        match = fixture(quoted=True, **inputs)
        assert plain.plan == match.plan
        assert plain.reference_only and not plain.halted and not plain.stale and plain.positions == 0
        assert plain.plan.amount == raw / 1_000_000 and plain.plan.gas_usd == gas
        assert match.token.entry_quote_raw == raw and match.token.return_quote_raw == raw
        assert not plain.token.quote_full and plain.token.entry_quote_raw is None
        assert quote_problem(plain.token, plain.plan, plain.now) == "Missing full entry and exit quotes"
        assert quote_problem(match.token, match.plan, match.now) == ""
        for sol, usdc in marks:
            view = dict(reference(inputs.get("capital")), sol_price=sol, usdc_price=usdc)
            for ctx in (plain, match):
                plan, limits = api["plan_and_limits"](ctx.token, view)
                assert (plan, limits) == (ctx.plan, ctx.limits)
                assert api["make_plan"](ctx.token, view) == ctx.plan
                unchanged += 1
            assert plain.token.quote_usdc_price is None and match.token.quote_usdc_price == 1.
            assert not set(view).intersection({"received","server","age","source"})
        rows.append([name, raw, gas, plain.plan.slippage_pct])
    assert [f.name for f in fields(plain.plan)] == ["amount", "slippage_pct", "gas_usd", "fee_pct"]
    for calm in (True, False):
        ctx = fixture(liquidity=30000, calm=calm, quoted=True, returned=515000, tokens_quote_raw=511138)
        t = ctx.token
        assert (t.entry_quote_raw, t.tokens_quote_raw, t.return_quote_raw) == (500000, 511138, 515000)
        assert (t.price, t.quote_usdc_price, t.mint_decimals) == (1.0, 1.0, 6)
        assert not quote_problem(t, ctx.plan, ctx.now) and ctx.plan == fixture(liquidity=30000, calm=calm).plan
    assert not any(k == "live" or k.startswith("live.") for k in set(sys.modules) - before)
    return {"staged_sha256": {f: sha256((STAGE/f).read_bytes()).hexdigest() for f in FILES},
            "fixture_sha256": sha256((HERE/"fixture.py").read_bytes()).hexdigest(),
            "columns": ["case", "raw_USDC", "gas_USD_per_leg", "slippage_pct"],
            "quoted_and_unquoted_same_plan": rows, "setup_cost": None,
            "synthetic_marks": [list(x) for x in marks], "mark_invariant_plans": unchanged,
            "mark_provenance": None, "additional_quoted_inputs": {"calm": [True, False], "liquidity": 30000,
                "entry_quote_raw": 500000, "tokens_quote_raw": 511138, "return_quote_raw": 515000,
                "price": 1, "quote_usdc_price": 1, "mint_decimals": 6}}


if __name__ == "__main__":
    if check() != json.loads((HERE / "Plans.json").read_bytes()):
        raise SystemExit("Reference plan evidence changed")
    print("PASS 9 quoted/unquoted cases, 54 unchanged plans under added marks, 2 additional quotes")
