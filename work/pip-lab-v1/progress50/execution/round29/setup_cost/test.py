"""Read reviewed sources as text. Exercise only pinned, synchronous quote helpers."""
import ast
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as NS

app = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus"


def read(path, digest):
    raw = (app / path).read_bytes()
    assert sha256(raw).hexdigest() == digest, path
    return ast.parse(raw)


def function(tree, name):
    node, = (n for n in tree.body if getattr(n, "name", None) == name)
    return node


models = read("core/models.py", "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a")
defs = {n.targets[0].id: n.value for n in models.body if isinstance(n, ast.Assign)}
assert ast.literal_eval(defs["VETOES"].args[0]) == {"RUG_GUARD", "MACRO_CHIEF"}
assert ast.literal_eval(defs["APPROVALS"]) == 10
assert ast.literal_eval(defs["MAX_SLIPPAGE_PCT"]) == 1
engine = read("core/voting_engine.py", "73ef1fc0ed406bc431dd96e211108bf8aa43f1e5782c311b58c007c7897e6470")
tally = ast.unparse(function(engine, "tally"))
assert "a in VETOES and seen[a]['vote'] != 'YES'" in tally
assert "yes >= APPROVALS and (not vetoes) and (not errors)" in tally
risk = read("agents/risk.py", "71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee")
macro = function(risk, "macro_chief")
assert isinstance(macro, ast.AsyncFunctionDef)
assert [node.lineno for node in ast.walk(macro) if isinstance(node, ast.If)] == [68, 70, 74, 77, 79, 81, 85]
assert ast.unparse(macro.body[-2].test) == "ok"
assert ast.unparse(macro.body[-2].body[-1].test) == "(issue := route_risk(c, ctx.plan, ctx.now))"
assert "route_risk" not in ast.unparse(function(risk, "rug_guard"))
quotes = read("data/entry_quotes.py", "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c")
assert "return abs(float(value))" in ast.unparse(function(quotes, "_impact"))
assert "impact_pct=max(impact, reverse_impact)" in ast.unparse(quotes)

common = read("agents/common.py", "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1")
proof = read("agents/proof.py", "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b")
assert "QUOTE_TTL = 60" in ast.unparse(proof)
selected = [function(common, n) for n in ("number", "fresh")]
selected += [function(proof, n) for n in ("count", "quote_problem", "impact_text", "quoted_costs", "route_risk")]
assert all(type(n) is ast.FunctionDef and not n.decorator_list for n in selected)
safe = dict(Decimal=Decimal, localcontext=localcontext, QUOTE_TTL=60, MAX_SLIPPAGE_PCT=1.0,
            Candidate=NS, Plan=NS, __builtins__=dict(object=object, type=type, int=int, float=float, bool=bool,
            str=str, tuple=tuple, all=all, min=min, max=max, round=round))
exec(compile(ast.Module(body=selected, type_ignores=[]), "<reviewed synchronous helpers>", "exec"), safe)
base = dict(quote_full=True, quote_status="verified", pair="P", mint="M", quote_pool="P",
            quote_mint_in_scope="M", quote_at=940, exit_quote_at=952, entry_quote_raw=500000,
            tokens_quote_raw=40, return_quote_raw=481200, quote_usdc_price=None, impact_pct=1.0)


def result(gas=0.0031, **updates):
    return safe["route_risk"](NS(**(base | updates)), NS(amount=0.50, gas_usd=gas), 1000)


for direction in (-1, 1):
    for side in (0, 1):
        for size in (0.999999, 1.0, 1.000001):
            legs = [0.1, 0.1]
            legs[side] = direction * size
            answer = result(impact_pct=max(map(abs, legs)))
            assert (answer == "") if size <= 1 else answer.startswith("Impact 1.000001%")
assert result(impact_pct=-0.5) == "Unknown price impact"
assert result(impact_pct=None) == "Unknown price impact"
assert result(quote_full=False, quote_status="entry unavailable") == "entry unavailable"
assert result(quote_full=False) == "Missing full entry and exit quotes"
assert result(quote_at=939) == "Entry quote expired or missing"
assert result(exit_quote_at=953) == "Entry and exit quotes do not belong to one check"
assert result(gas=None) == "Unknown network fee"
assert result(return_quote_raw=481199).startswith("Entry and immediate exit could cost")
assert result() == ""
print("12 signed leg cases and 9 proof cases passed. Static risk and veto checks passed.")
