"""Synthetic guard comparison only. Does not execute the pipeline or modify quotes."""
import ast
from dataclasses import replace
from hashlib import sha256
from math import nextafter, inf
from pathlib import Path
from types import SimpleNamespace
import runpy


BASE = runpy.run_path(str(Path(__file__).with_name("verify.py")))
SOURCE = BASE["ROOT"] / "core/pipeline.py"
PIN = "bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1"


def expression():
    data = SOURCE.read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("Trial pipeline changed")
    test, = [n.test for n in ast.walk(ast.parse(data)) if isinstance(n, ast.If) and n.lineno == 774]
    if ast.unparse(test) != "decision.approved and current != book and (not preview)":
        raise ValueError("Guard changed")
    return compile(ast.Expression(test), "<trial02 recheck predicate>", "eval")


def verify():
    if not __debug__:
        raise ValueError("Assertions required")
    condition = expression()
    priced, check_rate, problem = BASE["isolated"]()
    plan = SimpleNamespace(amount=.5)
    order = BASE["pair"]()
    build = replace(order, quote_usdc_price=1.)

    def branch(rate, approved=True, preview=False, other=0, prior=1.):
        return eval(condition, {"__builtins__": {}}, dict(
            decision=SimpleNamespace(approved=approved), preview=preview,
            current={"usdc_price": rate, "marker": other}, book={"usdc_price": prior, "marker": 0}))

    def supported(method, pair, now_rate):
        # Method denotes the independently recorded selection, not an inferred default.
        if problem(pair, plan, 1000):
            return False
        old = pair.quote_usdc_price
        if method == "Order":
            return old is None
        return method == "Build" and priced(pair, old) and priced(pair, now_rate) and old == now_rate

    step = nextafter(1., inf)
    assert not branch(1) and not branch(1., prior=True)
    assert branch(step) and priced(build, step) and not check_rate(build, step).quote_full
    assert not branch(True) and not priced(build, True) and not check_rate(build, True).quote_full
    assert not branch(step, approved=False) and not branch(step, preview=True)
    assert branch(True, other=1)
    assert not problem(build, plan, 1000)
    # Invalidating the rate normally removes every leg. It cannot become valid Order evidence.
    cleared = check_rate(build, True)
    assert cleared.quote_usdc_price is None and not supported("Order", cleared, 1.)
    assert not supported("Build", cleared, 1.)
    # Missing only the binding gives the same object values as an unbound Order.
    lost = replace(build, quote_usdc_price=None)
    assert lost == order and not problem(lost, plan, 1000)
    assert check_rate(lost, step) is lost
    assert not supported("Build", lost, step) and not supported(None, lost, step)
    assert supported("Order", order, step) and not supported("Order", build, 1.)
    assert not supported("Build", replace(build, quote_usdc_price=True), 1.)
    assert not supported("Build", build, True)
    assert not supported("Build", build, step)
    assert supported("Build", build, 1) and supported("Build", build, 1.)
    assert supported("Build", replace(build, quote_usdc_price=.995), .995)
    assert supported("Build", replace(build, quote_usdc_price=1.005), 1.005)
    return {"one_step_detected": True, "boolean_change_detected_by_dict": False,
            "cleared_pair_rejected": True, "missing_build_binding_rejected_by_method": True}


if __name__ == "__main__":
    print(verify())
