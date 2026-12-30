"""Arithmetic-only synthetic checks. The input is already a reverse minimum.

Trial02 agents/proof.py 89–116 subtracts network estimates from the minimum.
The additional plan estimate in agents/trade.py 61–74 is a separate gate.
For 820000 in, 819000 back at par and 20000 per leg, 779000 meets 95%.
Subtracting another 0.30% of 819000 would incorrectly leave only 776543.

Meeting the arithmetic threshold does not show a Build pair exists. For a
common spot and USDC rate the per-leg upper price checks (live/admission.py
314–339) imply 500000 × 1.03² = 530450 at most. The 535000 threshold in
the high-fee synthetic case would already exceed that conditional ceiling.
"""

from fractions import Fraction
from itertools import product


def _oracle(size, gas, rate):
    # Test all pairings of nominal and bound valuation independently. Both
    # network allowances remain dollar amounts throughout the comparisons.
    r = Fraction(rate or "1")
    usd = r.denominator
    prices = tuple(product((usd, r.numerator), repeat=2))

    def enough(back, percent):
        return all(100 * (back * out - 2 * gas * usd) >= percent * size * paid
                   for paid, out in prices)

    def first(percent):
        lo, hi = 0, 2_000_000
        while hi > lo + 1:
            mid = (lo + hi) // 2
            if enough(mid, percent):
                hi = mid
            else:
                lo = mid
        if enough(lo, percent) or not enough(hi, percent):
            raise AssertionError("boundary not bracketed")
        return hi

    return first(95), first(100)


def _text(ticks):
    units, rest = divmod(ticks, 10**14)
    return f"{units}.{rest:014d}".rstrip("0").rstrip(".")


def tests(fn) -> int:
    n = 0

    def check(size, back, gas, rate, expected=None):
        nonlocal n
        need, restore = _oracle(size, gas, rate)
        if expected is not None and (back >= need) != expected:
            raise AssertionError("bad crossing fixture")
        correct = dict(need95=need, restore=restore, meets=back >= need, fees=gas + gas)
        got = fn(size, back, gas, rate)
        n += 1
        if type(got) is not dict:
            raise AssertionError("result type")
        for k, v in correct.items():
            if k not in got or type(got[k]) is not type(v) or got[k] != v:
                raise AssertionError((size, back, gas, rate, k, v, got.get(k)))

    for size, gas, par in ((500_000, 20_000, 515_000), (820_000, 20_000, 819_000),
                           (500_000, 30_000, 535_000)):
        for rate in (None, "1", "0.995", "1.005", "0.99999999999999", "1.00000000000001"):
            need, restore = _oracle(size, gas, rate)
            for back in (need - 1, need, restore - 1, restore):
                check(size, back, gas, rate)
        # Hold the return one micro above the at-par hurdle. Moving a single
        # rate tick away from the feasible interval flips the verdict.
        back = par + 1
        low = -(-(par * 10**14) // back)
        high = (back - 2 * gas) * 10**14 // (par - 2 * gas)
        for ticks, expected in ((low - 1, False), (low, True),
                                (high, True), (high + 1, False)):
            check(size, back, gas, _text(ticks), expected)
        check(size, par, gas, "0.995", False)
        check(size, par, gas, "1.005", False)
    check(500_000, 1, 20_000, None, False)
    check(820_000, 2**64 - 1, 20_000, "0.995", True)

    baseline = [500_000, 515_000, 20_000, "1"]
    for index, values in enumerate((
        (500_000.0, True, 499_999, 820_001, "500000"),
        (False, True, 0, -1, 2**64, "515000", 515_000.0),
        (True, 0, -1, 19_999, 30_001, 20_000.0, "20000"),
        (True, 1, 1.0, "", "NaN", "1e0", "1.000000000000001",
         "0.99499999999999", "1.00500000000001", " 1", "1\n"),
    )):
        for value in values:
            args = baseline.copy()
            args[index] = value
            try:
                fn(*args)
            except ValueError:
                n += 1
            else:
                raise AssertionError(("accepted malformed input", args))
    try:
        fn(820_000, 819_000, 30_000, "1")
    except ValueError:
        return n + 1
    raise AssertionError("unexpected 820000 fee profile")
