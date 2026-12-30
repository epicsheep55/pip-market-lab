"""PIP-409 synthetic peer-median and counting checks."""
from fractions import Fraction
from itertools import product
from statistics import median


def wins(values):
    flags = []
    for i, value in enumerate(values):
        peers = sorted(values[:i] + values[i+1:])
        flags.append(2 * value > peers[2] + peers[3])
    return tuple(flags)


def check():
    patterns = 0
    for values in product((-1, 0, 1), repeat=7):
        exact = tuple(Fraction(v, 100) for v in values)
        direct = tuple(x > median(exact[:i] + exact[i+1:]) for i, x in enumerate(exact))
        assert wins(values) == direct
        patterns += 1
    # The middle coin can beat the average of the peers' two central returns.
    assert wins((-6, -5, -4, -2, -1, 0, 1))[3]
    assert not wins((-6, -5, -4, -2, 0, 1, 2))[3]
    assert not any(wins((3,) * 7))
    # Bounded voting. A larger win does not add any extra points.
    assert wins((2, 1, 1, 1, 1, 1, 1)) == wins((200, 1, 1, 1, 1, 1, 1))
    day = [(2, 1, 1, 1, 1, 1, 1)] * 5 + [(-12, 1, 1, 1, 1, 1, 1)]
    scores = tuple(map(sum, zip(*(wins(x) for x in day))))
    assert scores == (5, 0, 0, 0, 0, 0, 0)
    assert Fraction(102, 100) ** 5 * Fraction(88, 100) < 1
    assert patterns == 2187
    return {"median_patterns": patterns, "candidate_comparisons": 7 * patterns,
            "median_boundaries": 5}
