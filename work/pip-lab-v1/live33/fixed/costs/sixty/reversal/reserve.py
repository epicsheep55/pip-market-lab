"""Integer envelope for hypothetical reservations, without reading any charge.

The nominal $0.60 target outranks the profile floor throughout this narrow
rate interval. If the broad ceiling already accommodates the converted
target, every smaller hypothetical reserve gives the same result. Otherwise
the selected units are nonincreasing in the measured reserve.
"""
from fractions import Fraction


def _envelope(sol, rate):
    s, r = Fraction(sol), Fraction(rate)
    # Common integer scale for raw USDC and a lamport at the supplied marks.
    scale = 1000 * s.denominator * r.denominator
    native = s.numerator * r.denominator
    usdc = 1000 * s.denominator * r.numerator
    cap = 800_000 * scale

    def room(reserve):
        return (cap - (reserve + 50_000) * native) // max(scale, usdc)

    if room(5_000_000) * min(scale, usdc) < 400_000 * scale:
        return None
    target = 600_000 * scale // usdc
    assert target * min(scale, usdc) >= 400_000 * scale

    def first_below(limit):
        lo, hi = 1, 5_000_001
        while lo < hi:
            mid = (lo + hi) // 2
            if min(target, room(mid)) < limit:
                hi = mid
            else:
                lo = mid + 1
        return lo

    lower, upper = first_below(600_001), first_below(600_000) - 1
    return (lower, upper) if lower <= upper else None


def tests(fn) -> int:
    count = 0
    for sol in ("30", "60", "79.2", "79.21"):
        for rate in ("0.995", "0.999998", "1", "1.0000000000000002"):
            expected = _envelope(sol, rate)
            got = fn(sol, rate)
            if expected is None:
                assert got is None
            else:
                assert type(got) is tuple and all(type(n) is int for n in got)
                assert got == expected
            count += 1
    return count
