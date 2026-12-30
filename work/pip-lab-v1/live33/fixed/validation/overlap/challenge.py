"""Saved at shutdown. Initial diagnostic sampled. Refresh assertions still unrun."""
from math import inf, nextafter
from pathlib import Path
import runpy


def verify():
    p = runpy.run_path(str(Path(__file__).resolve().parents[1] / "parity.py"))
    e = p["load"]()
    f = p["EXEC"]["check"]()["pair"]
    build = p["candidate"](e, f, "Build")
    order = p["candidate"](e, f, "Order")
    plan = e["Plan"](.5, 1)
    step = nextafter(1., inf)

    def diagnostic(rate, token=build, method="Build"):
        return p["diagnostic"](e, method, token, plan, f["finished"], rate)

    def refresh(old, current, token=build, approved=True, amount=.5):
        return p["refresh"](e, token, plan, old=old, current=current,
                            approved=approved, amount=amount)

    for value in (None, True, False, "1", .994, 1.006, float("nan"), inf):
        assert diagnostic(value) == "current_rate_unverified"
    for value in (step, .995, 1.005, .997):
        assert diagnostic(value) == "rate_changed"
    assert diagnostic(1.) == "same_bound_rate"
    assert diagnostic(1., order) == "bound_rate_missing"
    assert diagnostic(1., method="Order") == "origin_mismatch"
    for old, current in ((None, None), (.997, .997), (1., True), (1., 1.)):
        observed = refresh(old, current)
        assert observed is build
        assert diagnostic(None, observed) == "current_rate_unverified"
        assert diagnostic(step, observed) == "rate_changed"
        assert diagnostic(1., observed) == "same_bound_rate"
    assert refresh(1., step, approved=False) is build
    assert refresh(1., None, order) is order
    cleared = [refresh(1., None), refresh(1., step), refresh(.997, 1.001),
               refresh(1., 1., amount=.51)]
    for token in cleared:
        assert token.quote_full is False and token.quote_usdc_price is None
        for old, current in ((None, 1.), (step, 1.), (1., True), (1., 1.)):
            after = refresh(old, current, token)
            assert after.quote_full is False
            for method in ("Build", "Order"):
                assert diagnostic(1., after, method) == "proof_rejected"
    return dict(cleared=len(cleared), attempts=16, restored=0)
