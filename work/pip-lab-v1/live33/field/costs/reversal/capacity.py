"""Nominal denomination check for cycles 17738–17749, in millionths.

The release has no counted pair at either size. A substitution is invisible
on that input, so the single check includes a synthetic one-count contrast.
These are arithmetic weights only.
"""


def _weights(n50, n82):
    nominal = 500_000 * n50 + 820_000 * n82
    return nominal, 95 * nominal // 100


def tests(projected) -> int:
    matched = (3, 1, 2, 1, 3, 3, 3, 3, 3, 3, 3, 3)
    assert projected == [(17738 + i, n, 0, 0, 0) for i, n in enumerate(matched)]
    n50 = sum(row[2] for row in projected)
    n82 = sum(row[3] for row in projected)
    assert _weights(n50, n82) == (0, 0)
    # Add one synthetic count to each alternative, never to the release.
    fifty, eighty_two = _weights(n50 + 1, n82), _weights(n50, n82 + 1)
    assert fifty == (500_000, 475_000) and eighty_two == (820_000, 779_000)
    assert tuple(b - a for a, b in zip(fifty, eighty_two)) == (320_000, 304_000)
    return 1
