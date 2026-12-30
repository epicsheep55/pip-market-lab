"""Tight arithmetic bound for par, shared spot and exactly 75 bps on each side.

Let V be the value of the guaranteed token lot in micro-USDC. The buy
upper band implies V <= 103 P / 100 because the minimum never exceeds the
quoted lot. The reverse uses that minimum, so its quoted return Q obeys
10000 Q <= 10609 P. For integer Q the guaranteed return is Q-floor(3 Q/400).
This is ceil(397 Q/400). A proposed guarantee G therefore needs
397 Q > 400 (G-1). Inverting that inequality rules out G+1 independently
of the token's precision or price. One raw token attains G in each fixture.

These are bounds on synthetic price and quantity checks alone. Lower
slippage settings or distinct spot marks would need their own proof.
"""


def _minimum(quoted):
    return quoted - quoted * 75 // 10_000


def _bands(size, unit_value, buy_quoted, sell_quoted):
    buy_value = unit_value * _minimum(buy_quoted)
    return (97 * size <= 100 * buy_value and
            100 * unit_value * buy_quoted <= 103 * size and
            97 * buy_value <= 100 * _minimum(sell_quoted) and
            100 * sell_quoted <= 103 * buy_value)


def tests(upper) -> int:
    # size, value of the single token unit, sale quote, guaranteed return.
    examples = ((500_000, 515_000, 530_450, 526_472),
                (750_000, 772_500, 795_675, 789_708),
                (820_000, 844_600, 869_938, 863_414))
    for size, unit, quote, guaranteed in examples:
        if (_minimum(1) != 1 or _minimum(quote) != guaranteed
                or not _bands(size, unit, 1, quote)):
            raise AssertionError("a proposed extremum failed a simultaneous price band")
        # Even the smallest sale quote that can deliver the next micro
        # violates the universal upper bound before any network allowance.
        first_impossible = 1 + 400 * guaranteed // 397
        if first_impossible * 10_000 <= size * 10_609:
            raise AssertionError("upper bound not established")
        if (_bands(size, unit + 1, 1, quote) or _bands(size, unit, 1, quote + 1)
                or _bands(size, 97 * size // 100 - 1, 1, 97 * size // 100 - 1)
                or _bands(size, unit, 1, 97 * unit // 100)):
            raise AssertionError("band violation missed")
        # At 820000 this naive haircut would understate the attainable
        # guarantee. The first leg rounds in token units, not in USDC.
        twice = (quote * 397**2 + 400**2 - 1) // 400**2
        if twice >= guaranteed:
            raise AssertionError("lost coarse-lot counterexample")
        actual = upper(size)
        if type(actual) is not int or actual != guaranteed:
            raise AssertionError((size, guaranteed, actual))
    return len(examples)
