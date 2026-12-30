"""Isolate trial02's pure price check and rounding expressions. No route reader."""
import ast
from dataclasses import dataclass
from decimal import Decimal, localcontext
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[2] / "operator" / "trial02"
PINS = {
    "live/admission.py": "c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
    "live/routes.py": "28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047",
    "agents/common.py": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    "data/route_preview.py": "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
}


def _tree(name):
    source = (STAGE / name).read_bytes()
    if sha256(source).hexdigest() != PINS[name]:
        raise AssertionError("Source changed: " + name)
    return ast.parse(source, filename=name)


@lru_cache(maxsize=1)
def _prices():
    env = {"__name__": __name__, "D": Decimal, "dataclass": dataclass,
           "localcontext": localcontext}
    for src, wanted in (("agents/common.py", {"number"}),
                        ("live/admission.py", {"Intent", "Blocked", "require", "validate_route_price"})):
        nodes = [node for node in _tree(src).body if getattr(node, "name", None) in wanted]
        if {node.name for node in nodes} != wanted:
            raise AssertionError(src)
        exec(compile(ast.Module(nodes, []), src, "exec", dont_inherit=True), env)
    return env


def validate(side, raw, minimum, quoted, spot=1.0, decimals=6, usdc=1.0):
    """Same observed price for both legs. Exactly the numerical gate, no Build."""
    if side not in ("BUY", "SELL"):
        raise ValueError("side")
    env = _prices()
    order = env["Intent"]("synthetic", "TEST", side, raw, spot, decimals)
    try:
        env["validate_route_price"](order, decimals, minimum, quoted, spot,
                                    usdc=usdc, checking_exit=side == "SELL")
    except env["Blocked"]:
        return False
    return True


@lru_cache(maxsize=1)
def _expressions():
    slip, = [n.value.value for n in _tree("data/route_preview.py").body
             if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "SLIP"]
    if slip != 75:
        raise AssertionError("Unexpected slippage setting")
    functions = {f.name: f for f in _tree("live/routes.py").body if isinstance(f, ast.FunctionDef)}
    checks = []
    for fn, field in (("parse_build", "minimum"), ("recheck_route", "route.minimum")):
        expr, = [x.comparators[0] for x in ast.walk(functions[fn])
                 if isinstance(x, ast.Compare) and isinstance(x.ops[0], ast.Eq)
                 and ast.unparse(x.left) == field]
        checks.append(compile(ast.Expression(expr), fn, "eval"))
    return checks


def rounded(quoted):
    """Complement of the truncated 75 bp deduction checked against both source formulas."""
    if type(quoted) is not int or not 0 < quoted < 2**64:
        raise ValueError("quoted")
    result = quoted - (3 * quoted // 400)
    for expr in _expressions():
        if result != eval(expr, {"__builtins__": {}}, dict(out=quoted, slippage_bps=75, slip=75)):
            raise AssertionError("Minimum disagrees with staged expression")
    return result


def run():
    driver = HERE.parent / "lead" / "risk_cases.py"
    if sha256(driver.read_bytes()).hexdigest() != "f8cd1b292c5c6024bf38726c6574ba9fa442cd5640deaf75246e611d620c1933":
        raise AssertionError("Unexpected vote driver")
    module = runpy.run_path(str(driver))
    buy, buy_out = 750000, 746700
    units = rounded(buy_out)
    if units != 741100 or not validate("BUY", buy, units, buy_out):
        raise AssertionError("Entry band")
    if not 97 * buy <= 100 * units <= 100 * buy_out <= 103 * buy:
        raise AssertionError("Independent entry check")
    rows, contexts = [], []
    for shift in (0, 1):
        quote = 763333 + shift
        minimum = rounded(quote)
        ctx = module["fixture"](quoted=True, liquidity=75000.0, tokens_quote_raw=units,
                                returned=minimum, now=1000)
        if not (ctx.reference_only and ctx.token.price == ctx.token.quote_usdc_price == 1
                and ctx.token.mint_decimals == 6 and ctx.token.entry_quote_raw == buy
                and ctx.token.tokens_quote_raw == units and ctx.token.return_quote_raw == minimum
                and ctx.plan.amount == 0.75 and ctx.plan.gas_usd == 0.02):
            raise AssertionError("Fixture drift")
        contexts.append(ctx)
        votes = module["evaluate"](ctx)
        if tuple(v["vote"] for v in votes) != ("YES", "YES", "NO"):
            raise AssertionError(votes)
        actual = validate("SELL", units, minimum, quote)
        direct = 97 * units <= minimum * 100 <= quote * 100 <= 103 * units
        if not (minimum == 757609 and quote * 100 - units * 103 == 100 * shift
                and actual == direct == (shift == 0)):
            raise AssertionError("Sale price test")
        rows.append(dict(sell_out=quote, sell_min=minimum, band=actual,
                         projected_votes={v["agent"]: v["vote"] for v in votes}))
    if contexts[0] != contexts[1]:
        raise AssertionError("Ballot inputs differ")
    return dict(synthetic=True, units_per_dollar=1000000, bps=75, buy=buy, buy_out=buy_out,
                buy_min=units, sell_in=units, identical_projected_context=True, cases=rows)


def verify():
    actual = run()
    if actual != json.loads((HERE / "Band.json").read_text(encoding="utf-8")):
        raise AssertionError("Band receipt mismatch")
    return actual


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
