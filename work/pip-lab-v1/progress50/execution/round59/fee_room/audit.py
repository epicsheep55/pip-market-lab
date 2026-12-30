"""PIP-422. Invented 50-cent quotes only. Independent exact rational boundary."""
from collections import Counter
from fractions import Fraction
from math import ceil
import json

COST = "Entry and immediate exit could cost over 5% before rent"
UNKNOWN = "Unknown network fee"
BAD_RATE = "Invalid USDC price for this quote"


def _threshold(gas, rate):
    r = Fraction(1) if rate is None else Fraction(str(rate))
    minimum = (475000 * max(1, r) + 2000000 * Fraction(str(gas))) / min(1, r)
    cutoff = ceil(minimum)
    assert cutoff - 1 < minimum <= cutoff
    return cutoff


def _boundaries():
    for gas in (0, .00000025, .02, .03, .1):
        for rate in (None, .995, .99999999, 1, 1.00000001, 1.005):
            cutoff = _threshold(gas, rate)
            for delta in (-1, 0, 1):
                yield gas, rate, cutoff + delta, delta >= 0


def _expectations():
    assert _threshold(.02, None) == _threshold(.02, 1) == 515000
    assert _threshold(.03, None) == 535000
    assert _threshold(.02, .995) == 517588
    assert _threshold(.02, 1.005) == 517375
    assert {(.02, None, 515000, True), (.02, None, 514999, False),
            (.03, None, 535000, True)} <= set(_boundaries())
    for gas, rate, back, ok in _boundaries():
        yield "threshold", gas, rate, back, "" if ok else COST, True
    for gas in (None, "0.02", True, False, -.000001, .10000001):
        yield "fee_missing_or_invalid", gas, None, 515000, UNKNOWN, True
    for rate in (0, "1", False, True, .99499999, 1.00500001):
        yield "bad_rate", .02, rate, 515000, BAD_RATE, False
    yield "rate_before_fee", None, 1.01, 515000, BAD_RATE, False


def _verify():
    # Check the inverse bound with an independent integer cross-product.
    for gas, rate, back, allowed in _boundaries():
        f, d = Fraction(str(gas)).as_integer_ratio()
        r, s = Fraction(str(rate) if rate is not None else "1").as_integer_ratio()
        assert allowed == (20 * back * min(r, s) * d >=
                           19 * 500000 * max(r, s) * d + 40 * 1000000 * f * s)
    tally = Counter(case[0] for case in _expectations())
    assert tally == dict(threshold=90, fee_missing_or_invalid=6, bad_rate=6, rate_before_fee=1)
    return dict(tally)


def check(fixture, vote):
    cases = _verify()
    totals = Counter()
    for kind, gas, rate, back, reason, liquidity_ok in _expectations():
        ctx = fixture()
        assert ctx.plan.amount == .5 and ctx.token.entry_quote_raw == 500000
        ctx.plan.gas_usd = gas
        ctx.token.quote_usdc_price = rate
        ctx.token.return_quote_raw = back
        macro = vote(ctx)
        warden = vote(ctx, "LIQUIDITY_WARDEN")
        assert macro["agent"] == "MACRO_CHIEF" and warden["agent"] == "LIQUIDITY_WARDEN"
        assert macro["vote"] == ("NO" if reason else "YES"), (kind, gas, rate, back)
        assert macro["confidence"] == (100 if reason else 90)
        if reason:
            assert macro["reason"] == reason, (kind, gas, rate, back)
        assert warden["vote"] == ("YES" if liquidity_ok else "NO"), (kind, gas, rate, back)
        if not liquidity_ok:
            assert warden["reason"] == BAD_RATE
        totals[macro["vote"] + "_" + warden["vote"]] += 1
    cases["quote_before_fee"] = 0
    for gas, back in ((None, 515000), (None, 514999), (.02, 514999), (.03, 535000)):
        ctx = fixture()
        ctx.plan.gas_usd = gas
        ctx.token.return_quote_raw = back
        ctx.token.quote_full = False
        ctx.token.quote_status = "verified"
        macro, warden = vote(ctx), vote(ctx, "LIQUIDITY_WARDEN")
        assert macro["vote"] == warden["vote"] == "NO"
        assert macro["reason"] == warden["reason"] == "Missing full entry and exit quotes"
        cases["quote_before_fee"] += 1
        totals["NO_NO"] += 1
    assert totals == {"YES_YES": 60, "NO_YES": 36, "NO_NO": 11}
    return dict(cases=sum(totals.values()), groups=cases, macro_then_warden=dict(totals),
                min_back_at_2c=dict(par=_threshold(.02, None), low=_threshold(.02, .995),
                                   high=_threshold(.02, 1.005)))


if __name__ == "__main__":
    print(json.dumps(dict(oracle=_verify(), par_2c=_threshold(.02, None),
                          par_3c=_threshold(.03, None)), sort_keys=True))
