"""PIP-422 isolated arithmetic counterexample. Never changes the source or original reader."""
from __future__ import annotations
import ast
from decimal import Decimal, localcontext
from hashlib import sha256
from types import FunctionType


def exact(amount, entry):
    numerator, denominator = Decimal(str(amount)).as_integer_ratio()
    return numerator * 1_000_000 == denominator * entry


def check(lab, critic):
    env, fixture, original = lab["E"], lab["fixture"], lab["vote"]
    raw = (lab["SCREEN"] / "agents/proof.py").read_bytes()
    assert sha256(raw).hexdigest() == lab["PINS"]["agents/proof"]
    src = raw.decode("utf8")
    old = "Decimal(str(p.amount)) * 1_000_000 != c.entry_quote_raw"
    assert src.count(old) == 1
    revised = src.replace(old, "not exact(p.amount, c.entry_quote_raw)")
    check, = [n for n in ast.parse(revised).body if getattr(n, "name", "") == "quote_problem"]
    clone = dict(env, exact=exact)
    exec(compile(ast.Module([check], []), "<one isolated quantity comparison>", "exec"), clone)
    clone["route_risk"] = FunctionType(env["route_risk"].__code__, clone)
    revised_macro = FunctionType(env["macro_chief"].__code__, clone)

    def guarded(ctx):
        job = revised_macro(ctx)
        try:
            job.send(None)
        except StopIteration as done:
            return done.value["vote"]
        finally:
            job.close()
        raise AssertionError("unexpected async work")

    failures = []
    unchanged = 0
    for digits in (5, 28):
        with localcontext(prec=digits):
            for raw in (500000, 500001):
                x = fixture()
                x.plan.amount = .500001
                x.token.entry_quote_raw = raw
                before = original(x)["vote"]
                after = guarded(x)
                assert (before == "YES") == ((digits == 28) == (raw == 500001))
                assert (after == "YES") == (raw == 500001)
                assert original(x)["vote"] == before
                assert bool(critic["supplemental_hold"](x)) == (raw != 500001)
                failures.append(dict(precision=digits, entry_raw=raw, original=before, revised=after))
            # Cover common fixed and 8-dollar synthetic balance plan cent amounts.
            for cents in range(40, 101):
                for delta in (-1, 0, 1):
                    x = fixture()
                    x.plan.amount = cents / 100
                    x.token.entry_quote_raw = cents * 10000 + delta
                    a = env["quote_problem"](x.token, x.plan, x.now)
                    b = clone["quote_problem"](x.token, x.plan, x.now)
                    assert a == b and bool(b) == bool(delta)
                    unchanged += 1
    # Account boundary rejects nonfinite and boolean cash before ballot creation.
    for bad in (float("nan"), float("inf"), True):
        try:
            env["plan_and_limits"](fixture().token, dict(cash=bad, equity=10))
        except ValueError:
            continue
        raise AssertionError("malformed cash passed planning")
    return dict(invented_plan="0.500001", preserved_counterexample=failures, cent_controls=unchanged,
                invalid_cash_stopped_by_planner=3, normal_planner_path_established=False, deployed=False)
