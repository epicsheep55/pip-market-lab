"""Economic threshold alone for fixed retained sales after recorded charges.

All monetary results are USD per side except strict_micro, which counts whole
millionths of a dollar. No sizing, entry cap or cash availability is implied.
"""
from fractions import Fraction


def measure(n: int, net: Fraction) -> dict:
    """Return signed break-even, nonnegative allowance and strict grid maximum."""
    if type(n) is not int or n < 0 or type(net) is not Fraction:
        raise ValueError("expected nonnegative sale count and exact net dollars")
    if n == 0:
        return dict(signed=None, allowance=None, strict_micro=None, status="empty")
    signed = net / (2 * n)
    if signed < 0:
        return dict(signed=signed, allowance=None, strict_micro=None, status="negative")
    if signed == 0:
        return dict(signed=signed, allowance=signed, strict_micro=None, status="flat")
    # For A/B > 0 the largest integer k with k*B < A is (A-1)//B.
    scaled = signed * 1_000_000
    strict = (scaled.numerator - 1) // scaled.denominator
    return dict(signed=signed, allowance=signed, strict_micro=strict, status="positive")


def tests():
    """Exact boundary examples. Verify ending cash without rounding the margin."""
    f = Fraction
    micro = f(1, 1_000_000)
    fixtures = (
        (0, f(0), "empty", None, None, None),
        (1, -micro, "negative", -micro / 2, None, None),
        (4, f(0), "flat", f(0), f(0), None),
        (1, micro, "positive", micro / 2, micro / 2, 0),
        (1, 2 * micro, "positive", micro, micro, 0),
        (1, 3 * micro, "positive", 3 * micro / 2, 3 * micro / 2, 1),
        (3, 1199 * micro, "positive", 1199 * micro / 6, 1199 * micro / 6, 199),
        (3, 1200 * micro, "positive", 200 * micro, 200 * micro, 199),
        (3, 1201 * micro, "positive", 1201 * micro / 6, 1201 * micro / 6, 200),
        (9, f(1, 3), "positive", f(1, 54), f(1, 54), 18518),
    )
    count = 0
    for n, net, status, signed, allowance, strict in fixtures:
        actual = measure(n, net)
        if actual != dict(signed=signed, allowance=allowance, strict_micro=strict, status=status):
            raise AssertionError((n, net, actual))
        if signed is not None and (type(actual["signed"]) is not Fraction
                                   or 8 + net - n * signed - n * signed != 8):
            raise AssertionError("signed equality")
        if allowance is not None and type(actual["allowance"]) is not Fraction:
            raise AssertionError("exact allowance")
        if strict is not None:
            ending = 8 + net - 2 * n * strict * micro
            if type(actual["strict_micro"]) is not int or not (ending > 8 >= ending - 2 * n * micro):
                raise AssertionError("last profitable millionth and next unit")
        count += 1
    for n, net in ((-1, f(0)), (False, f(0)), (1, None), (1, 0), (f(1), f(0))):
        try:
            measure(n, net)
        except ValueError:
            count += 1
        else:
            raise AssertionError("invalid input accepted")
    return count
