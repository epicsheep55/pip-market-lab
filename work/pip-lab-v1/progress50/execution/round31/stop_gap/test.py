"""Read static source as text and exercise only the independent synthetic tier selection."""
import ast
from math import inf, nextafter
from pathlib import Path
from runpy import run_path
import sys

assert __debug__ and sys.version_info[:2] == (3, 12)
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
here = Path(__file__).resolve().parent
rule = run_path(str(here / "rule.py"))
market_cases, tier = rule["market_cases"], rule["tier"]
root = here.parents[5] / "outputs/crypto_consensus"


def source(file):
    return ast.parse((root / file).read_text("utf-8"))


def static_checks():
    number, = [n for n in source("agents/common.py").body if getattr(n, "name", "") == "number"]
    assert [ast.literal_eval(n) for n in number.args.defaults] == [0, 1e20]
    assert ast.unparse(number.body[0]) == "return type(x) in (int, float) and low <= x <= high"
    plan, = [n for n in source("agents/trade.py").body if getattr(n, "name", "") == "plan_and_limits"]
    calm, = [n for n in plan.body if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "calm"]
    assert ast.unparse(calm.value) == ("number(c.btc_change_pct, -2, 100) and "
        "number(c.sol_change_pct, -3, 100) and number(c.volatility_pct, 0, 12)")
    assignments = []
    for n in plan.body:
        statement = n.body[0] if isinstance(n, ast.If) else n
        if isinstance(statement, ast.Assign) and ast.unparse(statement.targets[0]) == "allocation":
            assignments.append((ast.unparse(n.test) if isinstance(n, ast.If) else None,
                                ast.literal_eval(statement.value)))
    assert assignments == [(None, "0.05"), ("calm and number(c.liquidity_usd, 50000)", "0.075"),
        ("calm and number(c.liquidity_usd, 100000) and number(c.whale_wallets, 3)", "0.10")]
    assert "macro_at" not in ast.unparse(plan) and "vote(" not in ast.unparse(plan)
    models = source("core/models.py")
    veto, = [n for n in models.body if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "VETOES"]
    assert "MACRO_CHIEF" in ast.literal_eval(veto.value.args[0])
    candidate, = [n for n in models.body if getattr(n, "name", "") == "Candidate"]
    defaults = {n.target.id for n in candidate.body if isinstance(n, ast.AnnAssign)
                and isinstance(n.value, ast.Constant) and n.value.value is None}
    assert set(market_cases()["calm-high"]) | {"macro_at"} <= defaults


static_checks()
cases = market_cases()
low, middle, high, adverse = (True, "0.05"), (True, "0.075"), (True, "0.10"), (False, "0.05")
expected = {"calm-low": low, "calm-middle": middle, "calm-high": high,
            "adverse-high": adverse, "unknown-high": adverse}
assert set(cases) == set(expected)
count = 0


def expect(row, result):
    global count
    assert tier(row) == result
    count += 1


for key, case in cases.items():
    expect(case, expected[key])
base = cases["calm-high"]
for key, minimum, maximum in (("btc_change_pct", -2, 100), ("sol_change_pct", -3, 100),
                              ("volatility_pct", 0, 12)):
    for value in (minimum, maximum):
        expect(dict(base, **{key: value}), high)
    for value in (nextafter(minimum, -inf), nextafter(maximum, inf)):
        expect(dict(base, **{key: value}), adverse)
for key, rejected in (("btc_change_pct", adverse), ("sol_change_pct", adverse),
                      ("volatility_pct", adverse), ("liquidity_usd", low), ("whale_wallets", middle)):
    expect({k: v for k, v in base.items() if k != key}, rejected)
    for value in (None, True, False, "5", float("nan"), inf, -inf, nextafter(1e20, inf)):
        expect(dict(base, **{key: value}), rejected)
for key, minimum, below, at in (("liquidity_usd", 50_000, low, middle),
                                ("liquidity_usd", 100_000, middle, high),
                                ("whale_wallets", 3, middle, high)):
    expect(dict(base, **{key: nextafter(minimum, -inf)}), below)
    expect(dict(base, **{key: minimum}), at)
expect(dict(base, whale_wallets=3.5), high)  # Source number() is not an integer-count validator.
expect(dict(base, macro_at=None, MACRO_CHIEF="NO"), high)
expect(dict(cases["adverse-high"], macro_at=100, MACRO_CHIEF="YES"), adverse)
expect({}, adverse)
print("Source thresholds, optional fields and veto verified.", count, "synthetic checks passed.")
