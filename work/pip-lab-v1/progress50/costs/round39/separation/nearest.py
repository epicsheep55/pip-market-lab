"""Distance to the supplied whole-cent grid, without deriving order limits."""
from bisect import bisect_right
from decimal import Decimal, localcontext
from fractions import Fraction


def nearest(rejected, intervals):
    """Change is fitting price minus close, in USD. Preserve the close's scale."""
    if not rejected:
        return None
    if not intervals:
        raise ValueError('A rejected price has no fitting cent to compare')
    starts = []
    previous = 0
    for low, high in intervals:
        if type(low) is not int or type(high) is not int or not previous < low <= high:
            raise ValueError('Expected ordered, disjoint, positive whole-cent intervals')
        starts.append(low)
        previous = high

    below = above = gap = 0
    best = None
    for decision, price in rejected.items():
        if (type(decision) is not int or not isinstance(price, Decimal)
                or not price.is_finite() or price <= 0):
            raise ValueError('Expected integer decision times and positive finite Decimal closes')
        # Compare integer ratios, avoiding a premature rounding of subcent closes.
        numerator, denominator = price.as_integer_ratio()
        scaled = numerator * 100
        if scaled < starts[0] * denominator:
            below += 1
        elif scaled > previous * denominator:
            above += 1
        else:
            gap += 1
        floor = scaled // denominator
        i = bisect_right(starts, floor)
        choices = []
        if i:
            high = intervals[i-1][1]
            # Either adjacent cent inside this interval or its upper endpoint.
            choices.extend((min(floor, high), min(floor+1, high)))
        if i < len(starts):
            choices.append(starts[i])
        distance, cents = min((abs(q*denominator - scaled), q) for q in choices)
        key = (Fraction(distance, denominator), decision, cents)
        if best is None or key < best:
            best = key

    _, decision, cents = best
    price = rejected[decision]
    with localcontext() as ctx:
        shape = price.as_tuple()
        ctx.prec = len(shape.digits) + abs(shape.exponent) + len(str(cents)) + 3
        change = Decimal(cents).scaleb(-2) - price
    return dict(decision=decision, price=str(price), closest_cents=cents,
                change=str(change), below=below, above=above, gap=gap)


def tests():
    assert nearest({}, []) is None
    count = 1
    # Expected signed changes are literal, independent of the interval search.
    examples = [
        ({30: '0.9900', 10: '2.0100'}, [(100, 200)], 10, 200, '-0.0100', (1, 1, 0)),
        ({30: '2.01', 10: '0.99'}, [(100, 200)], 10, 100, '0.01', (1, 1, 0)),
        ({11: '1.00000'}, [(99, 99), (101, 101)], 11, 99, '-0.01000', (0, 0, 1)),
        ({13: '1.015'}, [(100, 104)], 13, 101, '-0.005', (0, 0, 1)),
        ({17: '1.0049'}, [(100, 104)], 17, 100, '-0.0049', (0, 0, 1)),
        ({19: '1.0051'}, [(100, 104)], 19, 101, '0.0049', (0, 0, 1)),
        ({1: '0.7', 2: '1.012', 3: '1.05', 4: '1.31'}, [(80, 100), (106, 130)],
         3, 106, '0.01', (1, 1, 2)),
        ({9: '0.0001'}, [(1, 1)], 9, 1, '0.0099', (1, 0, 0)),
        ({8: '1.005000000000000000000000000001'}, [(1, 10**15)],
         8, 101, '0.004999999999999999999999999999', (0, 0, 1)),
    ]
    for data, intervals, decision, q, delta, sides in examples:
        with localcontext() as ctx:
            ctx.prec = 4
            got = nearest({t: Decimal(p) for t, p in data.items()}, intervals)
        assert got == dict(decision=decision, price=data[decision], closest_cents=q,
                           change=delta, below=sides[0], above=sides[1], gap=sides[2])
        count += 1

    # Independent exhaustive comparison on a small, disjoint synthetic grid.
    grid = [(97, 98), (100, 100), (104, 107)]
    allowed = [97, 98, 100, 104, 105, 106, 107]
    for n in range(961, 1080):
        price = Decimal(n) / 1000
        expected = min(allowed, key=lambda q: (abs(10*q - n), q))
        got = nearest({7: price}, grid)
        assert got['closest_cents'] == expected and Decimal(got['change']) == Decimal(expected)/100 - price
    count += 1
    try:
        nearest({1: Decimal('0.5')}, [])
    except ValueError:
        count += 1
    else:
        raise AssertionError('Empty interval set produced a fitted price')
    return count
