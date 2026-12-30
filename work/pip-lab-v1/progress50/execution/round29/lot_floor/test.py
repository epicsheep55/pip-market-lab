"""Static control flow witnesses only. Never compile, import or run the source."""
import ast
from pathlib import Path

source = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus/data/entry_quotes.py"
tree = ast.parse(source.read_text("utf-8"))
fn = {n.name:n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
stmt = {n.lineno:n for n in ast.walk(tree) if isinstance(n,ast.stmt)}
leg = fn["_leg"]


def same(node, text):
    assert ast.dump(node) == ast.dump(ast.parse(text,mode="eval").body), node.lineno


def lines(nodes):
    return [n.lineno for n in nodes]


# Preview completes before the public order handler. The raw argument is evaluated first.
assert stmt[263] in leg.body and stmt[263].test.id == "preview_point"
assert lines(stmt[263].body) == [264,268,272,273,274]
same(stmt[272].value, '_route(c,data,src,dst,raw,_raw(data.get("outAmount")))')
assert ast.unparse(stmt[273].value.func) == "route_preview.measure"
assert isinstance(stmt[274],ast.Return)

# An invalid threshold, unknown impact and bad target together cannot reach the route.
assert lines(leg.body)[-11:] == [301,305,308,311,314,315,316,318,322,323,354]
same(stmt[315].value, '_raw(data.get("otherAmountThreshold"))')
same(stmt[89].exc, 'Unavailable("invalid quote amount")')
same(stmt[318].test, "type(bps) is not int or not 0<=bps<=75 or "
     "abs(minimum*10000-out*(10000-bps))>=10000 or minimum>out or minimum*10000<out*9925")
same(stmt[321].exc, 'Unavailable("invalid slippage threshold")')
same(stmt[322].value, "_impact(data)")
same(stmt[97].test, '"priceImpact" not in data')
same(stmt[101].exc, 'Unavailable("missing price impact")')
same(stmt[113].exc, 'Unavailable("invalid price impact")')
assert lines(fn["_impact"].body)[-2:] == [112,114]
same(stmt[114].value, "abs(float(value))")
same(stmt[324].value, "_route(c,data,src,dst,raw,out)")
assert lines(stmt[323].body) == [324]

# Within an otherwise well-formed four-step detour, the target gate precedes accounting.
same(stmt[193].test, "split_detour")
assert stmt[194].value.func.id == "_reject_split_detour"
assert lines(stmt[131].body)[-3:] == [138,144,145]
assert lines(stmt[138].body) == [139] and lines(stmt[139].body) == [140]
assert lines(fn["_reject_split_detour"].body)[-2:] == [149,155]
same(stmt[138].test, "i==3")
same(stmt[139].test, 'pool != c.pair or info["label"] != "Pump.fun Amm"')
for i in (140,213):
    same(stmt[i].exc, 'Unavailable("route misses audited pool")')
same(stmt[154].exc, 'Unavailable("partial or inconsistent route")')
same(stmt[155].exc, "_BridgeMismatch(issue,clmm_detour=True)")
assert stmt[244].exc.func.id == "_BridgeMismatch"

# The specific exception alone reaches the combined high-impact rejection.
handler, = stmt[323].handlers
assert handler.type.id == "_BridgeMismatch" and lines(handler.body)[:4] == [329,330,331,333]
for i in (331,411):
    same(stmt[i].test, "impact>MAX_SLIPPAGE_PCT")
assert [n.id for n in ast.walk(stmt[332]) if isinstance(n,ast.Name) and
        n.id in ("exc","impact")] == ["exc","impact"]
same(stmt[354].value, "at,minimum,impact")
assert lines(stmt[400].body)[3:7] == [406,411,414,415]
assert isinstance(stmt[411].body[0],ast.Return) and stmt[415].value.value.func.id == "_leg"
same(stmt[424].value.keywords[5].value, "max(impact,reverse_impact)")
print("Verified preview, public preconditions, target, detour and mixed impact precedence.")
