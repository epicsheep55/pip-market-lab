"""Isolate the branch before planning. All inputs and helper results are synthetic."""
from __future__ import annotations

import ast
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
from types import SimpleNamespace as Obj


path = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus/core/pipeline.py"
raw = path.read_bytes()
if sha256(raw).hexdigest() != "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687":
    raise ValueError("Reviewed pipeline changed")
tree = ast.parse(raw)


def one(line, kind):
    result, = (n for n in ast.walk(tree) if isinstance(n, kind) and n.lineno == line)
    return result


pure = [one(n, ast.FunctionDef) for n in (52, 62, 90, 110, 283, 291)]
routes = one(489, ast.AsyncFunctionDef)
chain = one(495, ast.If)
for line in (495, 497, 499, 501, 503):
    assert chain.lineno == line
    if line < 503:
        chain, = chain.orelse
cut, = chain.orelse
assert isinstance(cut, ast.Try) and ast.unparse(cut.body[0]) == "plan = make_plan(token, book)"
chain.orelse = [ast.Return(value=ast.Constant("plan boundary"))]
# Keep exactly the original first guards and conditions. Neither make_plan nor
# any later call is included. Return the first reason instead of clearing a quote.
prefix = ast.FunctionDef(name="prefix", args=routes.args, decorator_list=[], type_params=[],
                         body=routes.body[:4] + [ast.Return(value=ast.Name("reason", ast.Load()))])
assert prefix.body[3].lineno == 495
module = ast.fix_missing_locations(ast.Module(pure + [one(288, ast.Assign), prefix], type_ignores=[]))
assert not any(isinstance(n, (ast.Import, ast.ImportFrom, ast.Await)) for n in ast.walk(module))
builtins = (len, set, sum, enumerate, bool, isinstance, str, any)
env = dict(__builtins__={f.__name__: f for f in builtins},
           REQUIRED={"SNIPER_EXEC"}, MARKET="market", ENTRY_READY="ready",
           APPROVALS=10, AGENTS=range(12), SIGNER_LIMITS=(), OFF_CURVE="blocked", PUMP_SHARING="shared",
           time=Obj(time=lambda: 100), count=lambda x, threshold: x >= threshold,
           accumulation_signal=lambda t: t.flow, volume_signal=lambda t: t.volume,
           trigger=lambda t: t.chart, rug_issues=lambda t, _: t.issue,
           recent_sale=lambda t, _: t.sale, fee_room=lambda *_: False)
exec(compile(module, "<pinned pre-quote logic>", "exec"), env)
watcher = Obj(mode="live", watching=True, cycle=1)
market_expr = compile(ast.Expression(one(625, ast.Assign).value), "<market>", "eval")
defer_expr = compile(ast.Expression(one(628, ast.Assign).value), "<defer>", "eval")
assert "defer=i in deferred" in ast.unparse(one(632, ast.Assign))


def token(**kwargs):
    base = dict(source="live", migration_verified=True, issue=False, sale=True, dev_at=99,
                dev_status="known", dev_prior_launches=0, dev_rugs=0, dev_dumps=0,
                flow=False, volume=False, chart="failed")
    return Obj(**{**base, **kwargs})


def book(**kwargs):
    base = dict(mode="live", connected=True, funded=False, authorized=False, armed=False,
                pending=False, positions=[], halt_until=0, stale=False, reference_only=True)
    return {**base, **kwargs}


def screen(tokens, state, cycle=1):
    ctx = {**env, "self": Obj(mode="live", watching=True, cycle=cycle),
           "tokens": tokens, "book": state, "quote_time": 100}
    ctx["market"] = eval(market_expr, ctx)
    deferred = eval(defer_expr, ctx)
    return [env["prefix"](watcher, True, t, state, defer=i in deferred)
            for i, t in enumerate(tokens)]


results = Counter()
yn = (False, True)
for issue, migration, sold, halt, stale, slots, armed, signals in product(
        yn, (False, None, True), yn, yn, yn, range(5), yn, yn):
    t = token(issue=issue, migration_verified=migration, sale=sold,
              flow=signals, volume=signals, dev_prior_launches=int(signals))
    state = book(armed=armed, halt_until=200 if halt else 0, stale=stale, positions=[{}] * slots)
    actual, = screen([t], state)
    if issue or migration is False:
        want = "Quote skipped after a failed safety check"
    elif not sold:
        want = "Quote skipped · no verified recent independent sale"
    elif halt or stale or slots >= 3:
        want = "Quote skipped · account is unavailable or full"
    else:
        want = "plan boundary"
    assert actual == want, (actual, want)
    results[want] += 1

# Counterfactual controls for a different branch. No result below is a quote.
controls = Counter()
gap = "Quote deferred · Smart Money, Dev Check and Volume Flow cannot pass"
plan = "plan boundary"
market = book(entry_strategy="market", authorized=True, funded=True, armed=True)
other = book(armed=True, reference_only=False)
for state, cycle, expected in (
        (market, 1, [plan, plan]),
        (dict(market, reference_only=False), 1, [env["CHART_DEFERRED"]]*2),
        (book(reference_only=False), 1, [plan, plan]),
        (other, 1, [gap, gap]), (other, 5, [plan, gap]), (other, 10, [gap, plan])):
    actual = screen([token(), token()], state, cycle)
    assert actual == expected, actual
    controls[tuple(expected)] += 1
assert results.total() == 960
print("Reference cases", results.total(), dict(results))
print("Two-candidate contrasts", controls.total())
