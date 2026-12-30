"""Static AST inspection plus an independent model. No application execution."""
import ast
from decimal import Decimal as D
from pathlib import Path


def static():
    path = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus/data/entry_quotes.py"
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    defs = {f.name: f for f in tree.body if isinstance(f, ast.AsyncFunctionDef)}
    leg, pair = defs["_leg"], defs["enrich_quotes"]
    checks = []

    def expect(value):
        if not value:
            raise AssertionError(len(checks) + 1)
        checks.append(True)

    def match(node, code):
        expect(ast.dump(node) == ast.dump(ast.parse(code).body[0]))

    constants = {n.targets[0].id: n.value.value for n in tree.body if isinstance(n, ast.Assign)
                 and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant)}
    expect([constants[k] for k in ("_GAP", "_BATCH_SECONDS", "_LEG_SECONDS")] == [2.1, 20, 4.5])
    issuers = [f.name for f in tree.body if isinstance(f, ast.FunctionDef) for n in ast.walk(f)
               if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call)
               and ast.unparse(n.exc.func) == "_BridgeMismatch"]
    expect(issuers == ["_reject_split_detour", "_route"])
    expect(sum(isinstance(n, ast.Attribute) and n.attr == "next_alternate"
               and isinstance(n.ctx, ast.Store) for n in ast.walk(tree)) == 1)
    match(next(n for n in leg.body if isinstance(n, ast.Assign)
               and ast.unparse(n.targets[0]) == "pace.due"), "pace.due = time.monotonic() + _GAP")
    calls = [n for n in ast.walk(leg) if isinstance(n, ast.Call) and ast.unparse(n.func) == "_leg"]
    expect(len(calls) == 1)
    attempt, = [n for n in ast.walk(leg) if isinstance(n, ast.Try)]
    handler, = attempt.handlers
    expect(ast.unparse(handler.type) == "_BridgeMismatch")
    route, = attempt.body
    match(route, "_route(c, data, src, dst, raw, out)")
    expect(all(n.lineno < attempt.lineno for n in ast.walk(leg)
               if isinstance(n, ast.Call) and ast.unparse(n.func) in ("_request", "_impact")))
    preview, = [n for n in leg.body if isinstance(n, ast.If) and ast.unparse(n.test) == "preview_point"]
    expect(preview.end_lineno < attempt.lineno and isinstance(preview.body[-1], ast.Return))
    now, start, risk, repeat, exit_gate, cooldown, hint, narrow, recurse = handler.body
    match(now, "now = time.monotonic()")
    match(start, "start = max(now, pace.due)")
    expect(ast.unparse(risk.test) == "impact > MAX_SLIPPAGE_PCT" and isinstance(risk.body[0], ast.Raise))
    match(repeat, """if alternate or now < pace.next_alternate or start + (2 if entry is None else 1) * _LEG_SECONDS > deadline:
    raise""")
    expect(ast.unparse(exit_gate.test) == "entry is not None")
    match(exit_gate.body[0], "entry_at, entry_impact = entry")
    match(exit_gate.body[1], "gas = plan.gas_usd")
    match(exit_gate.body[2], "latest_age = 12 - (start - now) - _LEG_SECONDS")
    match(exit_gate.body[3], """if (entry_impact > MAX_SLIPPAGE_PCT or not 0 <= time.time() - entry_at <= latest_age
    or type(gas) not in (float, int) or not 0 <= gas <= .10
    or Decimal(minimum) < (Decimal(str(plan.amount)) * Decimal(".95") + 2 * Decimal(str(gas))) * 1_000_000):
    raise""")
    match(cooldown, "pace.next_alternate = now + _BATCH_SECONDS")
    match(hint, "retry = 'v4' if exc.clmm_detour else 'cp'")
    match(narrow, "if narrow_bridge: retry = 'clmm' if src == USDC else 'v4'")
    match(recurse, """return await _leg(client, pace, c, src, dst, raw, plan=plan, deadline=deadline,
          entry=entry, alternate=retry)""")
    batch, = [n for n in ast.walk(pair) if isinstance(n, ast.AsyncWith)]
    expect([ast.unparse(n.context_expr) for n in batch.items] == ["asyncio.timeout(_BATCH_SECONDS)", "pace.lock"])
    outer, = [n for n in ast.walk(pair) if isinstance(n, ast.Try)]
    match(outer.body[0], "pace = _PACING.setdefault(client, _Pace())")
    match(outer.body[1], "deadline = time.monotonic() + _BATCH_SECONDS")
    expect(outer.body[2] is batch)
    return len(checks)


def alternate(*, cause="bridge", preview=False, attempted=False, now=10, due=10,
              next_allowed=0, deadline=30, sale=False, age=0, gas=.02, minimum=515000,
              over=False, entry_over=False, clmm=False, narrow=False):
    # Invented 50-cent principal. Times are relative seconds, impact flags are symbolic.
    if cause != "bridge" or preview or attempted or over or now < next_allowed:
        return None
    start = max(now, due)
    if deadline - start < (4.5 if sale else 9):
        return None
    if sale:
        if entry_over or age < 0 or age + start - now > 7.5:
            return None
        if type(gas) not in (float, int) or not 0 <= gas <= .10:
            return None
        if minimum < 475000 + D(str(gas)) * 2000000:
            return None
    hint = ("v4" if sale else "clmm") if narrow else ("v4" if clmm else "cp")
    return hint, now + 20


def examples():
    cp, v4 = ("cp", 30), ("v4", 30)
    cases = [
        ({}, cp), (dict(clmm=True), v4), (dict(narrow=True), ("clmm", 30)),
        (dict(narrow=True, sale=True), v4), (dict(preview=True), None),
        (dict(attempted=True), None), (dict(over=True), None),
        (dict(next_allowed=10), cp), (dict(next_allowed=10.001), None),
        (dict(deadline=19), cp), (dict(deadline=18.999), None),
        (dict(deadline=19, due=10.001), None),
        (dict(sale=True, deadline=14.5), cp), (dict(sale=True, deadline=14.499), None),
        (dict(sale=True, age=7.5), cp), (dict(sale=True, age=7.501), None),
        (dict(sale=True, age=-.001), None), (dict(sale=True, age=6, due=11.5), cp),
        (dict(sale=True, age=6, due=11.501), None), (dict(sale=True, entry_over=True), None),
        (dict(sale=True, minimum=514999), None), (dict(sale=True, minimum=515000), cp),
        (dict(sale=True, gas=True), None), (dict(sale=True, gas=.101), None),
        (dict(sale=True, gas=.1, minimum=675000), cp), (dict(sale=True, gas=-.001), None),
    ]
    cases += [(dict(cause=c), None) for c in ("provider", "malformed", "rate_limit", "risk", "ordinary_rejection")]
    _, released = alternate()
    cases += [(dict(sale=True, now=15, next_allowed=released), None),
              (dict(now=30, deadline=50, next_allowed=released), ("cp", 50))]
    for options, expected in cases:
        if alternate(**options) != expected:
            raise AssertionError(options)
    return len(cases)


if __name__ == "__main__":
    print(f"{static()} static checks and {examples()} synthetic paths passed")
