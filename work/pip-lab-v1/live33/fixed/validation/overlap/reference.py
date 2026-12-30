"""Synthetic comparison of the rejected snapshot path with a scan-bound recheck."""
from dataclasses import replace
from decimal import Decimal
from math import inf, nextafter
from pathlib import Path
import runpy


def verify():
    if not __debug__:
        raise ValueError("Assertions required")
    base = Path(__file__).resolve().parents[1]
    p = runpy.run_path(str(base / "parity.py"))
    r = runpy.run_path(str(base / "recheck.py"))
    u = runpy.run_path(str(base.parent / "opportunity/lead/reference_rate.py"))
    e = p["load"]()
    f = p["EXEC"]["check"]()["pair"]
    plan = e["Plan"](.5, 1)
    original = p["candidate"](e, f, "Build")
    now, tick, cycle = 1003., 14_000_000_000, 8
    assert original.quote_usdc_price == 1. and original.observed_at == 999.
    assert e["route_risk"](original, plan, now)
    step = nextafter(1., inf)

    def capture(raw, *, candidate=original, price_age=0, mint_age=0):
        def stamp(age):
            return u["Stamp"](999., 10_000_000_000, age, 0.)
        return u["capture"](candidate, cycle=cycle, slot=800, block=800, raw_usdc=raw,
                            price_clock=stamp(price_age), mint_clock=stamp(mint_age))

    def check(token, proof, *, at=now, ns=tick, scan=cycle, bound=1.):
        def guard(c, wall, mono):
            rate = u["reference_usdc"](c, proof, cycle=scan, now=wall, tick_ns=mono)
            return (type(bound) in (int, float) and type(rate) is float
                    and rate == c.quote_usdc_price == bound)
        return r["recheck"](token, plan, guard, at, ns, clear_quote=e["clear_quote"],
                            quote_problem=e["quote_problem"])

    def cleared(t):
        assert t.quote_full is False and t.quote_status == r["INVALID"]
        assert t.quote_pool == t.quote_mint_in_scope == ""
        assert all(getattr(t, k) is None for k in ("quote_at", "exit_quote_at", "entry_quote_raw",
                   "tokens_quote_raw", "return_quote_raw", "impact_pct", "quote_usdc_price"))
        assert p["diagnostic"](e, "Build", t, plan, now, 1.) == "proof_rejected"

    match, drift = capture(1), capture(Decimal(str(step)))
    assert match and drift and capture(True) is None
    assert u["reference_usdc"](original, drift, cycle=cycle, now=now, tick_ns=tick) == step
    stale = [(None, None), (.997, .997), (1., True), (1., step), (1., None), (1., 1.)]
    cases = [(match, "same_bound_rate"), (None, "current_rate_unverified"),
             (capture(True), "current_rate_unverified"), (drift, "rate_changed")]
    kept = erased = 0
    for old, current in stale:
        token = p["refresh"](e, original, plan, old=old, current=current, approved=False)
        assert token is original
        for proof, expected in cases:
            rate = u["reference_usdc"](token, proof, cycle=cycle, now=now, tick_ns=tick)
            assert p["diagnostic"](e, "Build", token, plan, now, rate) == expected
            result = check(token, proof)
            if proof is match:
                assert result is token
                kept += 1
            else:
                cleared(result)
                cleared(check(result, match))
                erased += 1
    assert p["refresh"](e, original, plan, old=1., current=True, approved=True) is original
    assert not p["refresh"](e, original, plan, old=1., current=step, approved=True).quote_full
    cleared(check(original, match, scan=cycle+1))
    cleared(check(original, match, bound=True))
    cleared(check(replace(original, observed_at=998.), match))
    changed = replace(original, quote_usdc_price=step)
    cleared(check(changed, drift))
    assert check(changed, drift, bound=step) is changed  # deliberately lost original binding

    for rate in (.995, 1., 1.005):
        result = p["EXEC"]["run"](rate=rate)
        assert result["full"] is True
        token = p["candidate"](e, result, "Build")
        assert check(token, capture(Decimal(str(rate)), candidate=token), bound=rate) is token
        for side in (-inf, inf):
            other = nextafter(rate, side)
            proof = capture(Decimal(str(other)), candidate=token)
            assert (proof is not None) == (.995 <= other <= 1.005)
            cleared(check(token, proof, bound=rate))
    for rate in (nextafter(.995, -inf), nextafter(1.005, inf), True, None):
        result = p["EXEC"]["run"](rate=rate)
        assert result["full"] is False and result["sent"] == []

    # The older input expires at 1019 on the wall or 30e9 monotonic ns.
    for proof in (capture(1, price_age=40), capture(1, mint_age=10)):
        limit = 30_000_000_000
        assert check(original, proof, at=1019., ns=limit) is original
        for at, ns in ((nextafter(1019., inf), limit), (1019., limit+1),
                       (1019., 9_999_999_999)):
            assert not e["quote_problem"](original, plan, at)
            cleared(check(original, proof, at=at, ns=ns))
    deadline = original.quote_at + 60
    for at, expected in [(deadline, "same_bound_rate"), (nextafter(deadline, inf), "proof_rejected")]:
        assert p["diagnostic"](e, "Build", original, plan, at, 1.) == expected
    return dict(rejected_snapshots=len(stale), scan_checks=len(stale)*len(cases),
                unchanged=kept, erased=erased, restored=0, boundary_rates=3,
                clock_cases=8, lost_binding_control=True)


if __name__ == "__main__":
    print(verify())
