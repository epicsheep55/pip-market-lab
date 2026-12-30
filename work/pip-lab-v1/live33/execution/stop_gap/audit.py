"""PIP-461. Pinned scanner guards only. No requests, app imports or real clocks."""
import ast
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace


# Byte-identical to the inspected public files. Rechecks survive later installation changes.
DATA = Path(__file__).resolve().parents[3] / "progress50/steps/screen/before/data"
PINS = {
    "entry_quotes.py": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "route_preview.py": "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
}


def source(name):
    data = (DATA / name).read_bytes()
    assert sha256(data).hexdigest() == PINS[name], f"Recheck version of {name}"
    return ast.parse(data, name)


def one(tree, kind, line):
    node, = (n for n in ast.walk(tree) if isinstance(n, kind) and n.lineno == line)
    return node


def evaluate(expr, **inputs):
    return eval(compile(ast.Expression(expr), "<pinned scanner expression>", "eval"),
                {"__builtins__": {}, **inputs})


def check():
    entry = source("entry_quotes.py")
    preview = source("route_preview.py")
    # Assignment, dispatch and publication are distinct events. Both paths use local seconds.
    assert ast.unparse(one(entry, ast.Assign, 262)) == "at = time.time()"
    assert ast.unparse(one(entry, ast.Assign, 419)) == "now = time.time()"
    for line in (268, 301):
        request = one(entry, ast.Await, line).value
        assert request.func.id == "_request"
        assert {k.arg: ast.unparse(k.value) for k in request.keywords}["ttl"] == "8"
    for line in (274, 354):
        assert one(entry, ast.Return, line).value.elts[0].id == "at"
    assert ast.unparse(one(entry, ast.Assign, 399)) == "deadline = time.monotonic() + _BATCH_SECONDS"
    assert "migration_problem(c, now)" in ast.unparse(one(preview, ast.FunctionDef, 28))
    for line, instant in ((401, "time.time()"), (264, "at"), (422, "now")):
        assert f"route_preview.eligible(c, {instant})" in ast.unparse(one(entry, ast.If, line).test)

    wall_guard = one(entry, ast.If, 420).test

    def accepted(start, sale, finish):
        return not evaluate(wall_guard, at=start, back_at=sale, now=finish)

    t = 1_700_000_000
    for sale, finish, expected in ((4, 12, True), (4, 12.001, False),
                                   (-1, 3, False), (4, 3, False), (0, 0, True)):
        assert accepted(t, t + sale, t + finish) is expected
    # Same two 4s legs. A 5s wall adjustment during the sale fails the 12s guard.
    assert accepted(t, t + 4, t + 8)
    assert not accepted(t, t + 4, t + 13)

    # Conditional on a retryable /order bridge mismatch and passing other route checks.
    # Buy 4.3s, sale 3.3s, sale retry 4.45s. Each is below the 4.5s leg budget.
    gap, batch, leg = (ast.literal_eval(one(entry, ast.Assign, n).value) for n in (22, 23, 24))
    assert (gap, batch, leg) == (2.1, 20, 4.5)
    assert all(gap < d < leg for d in (4.3, 3.3, 4.45))
    assert 12 < 4.3 + 3.3 + 4.45 < batch
    pace = SimpleNamespace(due=4.3 + gap, next_alternate=0)
    start = max(7.6, pace.due)
    retry = dict(now=7.6, start=start, pace=pace, _LEG_SECONDS=leg, deadline=batch,
                 alternate="", entry=(t, 0))
    assert not evaluate(one(entry, ast.If, 333).test, **retry)
    latest_age = evaluate(one(entry, ast.Assign, 339).value, **retry)
    assert latest_age == 7.5

    def retry_blocked(age):
        return evaluate(one(entry, ast.If, 343).test, latest_age=latest_age, entry_impact=0,
                        MAX_SLIPPAGE_PCT=1, time=SimpleNamespace(time=lambda: t + age),
                        entry_at=t, gas=0.001, minimum=500000, plan=SimpleNamespace(amount=0.50),
                        type=type, int=int, float=float, Decimal=Decimal, str=str)

    assert retry_blocked(7.6) and not retry_blocked(7.4)
    assert not accepted(t, t + 7.6, t + 12.05)
    assert accepted(t, t + 7.4, t + 11.85)  # Clock moved back 0.20s during the initial sale.

    # Every normal failure return uses the cleared candidate. Only line 424 restores both legs.
    enrich = one(entry, ast.AsyncFunctionDef, 373)
    assert ast.unparse(one(enrich, ast.Assign, 380)) == "empty = clear_quote(c, '')"
    clear = one(entry, ast.Return, 359).value
    old = {k.arg: "old" for k in clear.keywords}
    cleared = evaluate(clear, replace=lambda obj, **kw: {**obj, **kw}, c=old, reason="")
    assert len(cleared) == 11 and not any(cleared.values())
    returns = [r for r in ast.walk(enrich) if isinstance(r, ast.Return)]
    for r in returns:
        call = r.value
        assert call.func.id == "replace" and call.args[0].id == "empty"
        fields = {k.arg: ast.unparse(k.value) for k in call.keywords}
        if r.lineno == 424:
            assert (fields["quote_at"], fields["exit_quote_at"], fields["quote_full"]) == (
                "at", "back_at", "True")
        else:
            assert set(fields) == {"quote_status"}
    assert any(r.lineno == 424 for r in returns)
    return dict(pins=PINS.copy(), timing_boundaries=5, failed_returns_cleared=len(returns)-1,
                local_request_seconds=True, ttl_argument=8, preview_eligibility_sites=3,
                forward_jump=dict(elapsed=8, wall=13, guard="reject"),
                sale_retry_rollback=dict(elapsed=12.05, wall=11.85, guard="pass"),
                synthetic_only=True)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
