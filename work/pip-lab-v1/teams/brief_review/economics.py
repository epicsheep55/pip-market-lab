"""PIP-117. An exhaustive whole-microdollar upper bound at parity."""
from functools import cache


CASES = {
    "s60_w170_n1_t0": (170,),
    "s60_w170_n1_t90": (170, 90),
    "s60_w170_n2_t90": (170, 165, 90),
    "s60_w170_n2_t0": (170, 165),
}
FEE = 50_000 * 60  # nanodollars per side


def setup(widths):
    return sum((width + 128) * 2575 * 60 for width in widths)


def fits(micro, rent):
    p = micro * 1000
    outlay = p + FEE + rent
    return (micro >= 420_000 and outlay <= 820_000_000
            and (p - 2 * FEE) * 100 >= 95 * p
            and 97 * p - 100 * FEE > 85 * outlay)


@cache
def possible(widths):
    rent = setup(widths)
    valid = [m for m in range(420_000, 820_001) if fits(m, rent)]
    if not valid:
        return None
    low, high = valid[0], valid[-1]
    assert len(valid) == high - low + 1
    assert not fits(low - 1, rent) and not fits(high + 1, rent)
    return low, high


def label(micro, widths):
    if micro is None:
        return "unknown"
    interval = possible(widths)
    if not interval or micro < interval[0]:
        return "none"
    return "proposed" if micro <= interval[1] else "smaller"
