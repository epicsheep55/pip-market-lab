"""Theoretical par bound only. Trial02 live/routes.py:364-366 and
live/admission.py:323-339 apply to the same spot in data/route_preview.py:96-109.

For quoted buy quantity q, the 75 bp minimum is q-j, j=floor(3q/400).
A reverse minimum of 860000 requires a quoted return of at least 866498.
The two upper 3% limits give 866498 <= 869938 (1-j/q), equivalently
869938 j <= 3440 q. For j=0 this holds throughout 1..133. For j=1 the
first possible q is 253 and the last is 266. For every j>=2,
q < 400(j+1)/3 <= 200j. Thus j/q > 1/200 > 3440/869938 excludes the
whole remaining tail. No inference about available prices or routes.
"""

from fractions import Fraction as F


def tests() -> int:
    p, back = 820_000, 866_498
    low, high = F(97, 100), F(103, 100)
    assert p * high**2 == 869_938
    assert back - 3 * back // 400 == 860_000
    assert back - 1 - 3 * (back - 1) // 400 == 859_999
    assert F(1, 200) > F(3440, 869_938)
    assert 3440 * 252 < 869_938 <= 3440 * 253
    # Construct a shared rational spot in microdollars per raw token unit.
    # Test both bands, including their lower sides, on every finite candidate.
    possible = []
    for q in range(1, 267):
        minimum = q - 3 * q // 400
        spot = p * high / q
        if (p * low <= minimum * spot <= q * spot <= p * high
                and minimum * spot * low <= 860_000 <= back <= minimum * spot * high):
            possible.append(q)
    assert possible == [*range(1, 134), *range(253, 267)]
    assert 3 * 266 // 400 == 1 and 3 * 267 // 400 == 2
    return 7
