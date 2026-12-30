"""Construct known prior ranks and test the market gate independently."""
from decimal import Decimal as D, localcontext


def test(gate):
    choose, names = gate["evaluate"], gate["SYMS"]
    checked = 0

    def check(value):
        nonlocal checked
        if not value:
            raise AssertionError(checked + 1)
        checked += 1

    def falling(n):
        # n of the 24 earlier ratios are exactly 1/2, all others equal 1.
        # The current ratio is also 1/2 and must not enter its own rank.
        p = [D(3)] * 168
        for i in range(25):
            p[-151 + i * 6] = D(2 ** (1 + max(n - i, 0)))
        p[-1] = D(1)
        return tuple(p)

    flat = (D(2),) * 168
    up = (*flat[:-1], D(3))
    base = {s: up if i < 4 else flat for i, s in enumerate(names)}
    a, b = names[-2:]
    check(choose(base) == dict(risers=4, decliners=0, lowest="", ties=0, symbol=""))
    for n in range(25):
        sample = {**base, a: falling(n)}
        check(choose(sample) == dict(risers=4, decliners=1, lowest=n, ties=1, symbol=a))
        check(choose({**sample, names[0]: flat}) == dict(risers=3, decliners=1, lowest=n, ties=1, symbol=""))
        check(choose({**sample, b: falling(n)}) == dict(risers=4, decliners=2, lowest=n, ties=2, symbol=""))
        if n:
            check(choose({**sample, b: falling(n - 1)})["symbol"] == b)
    # The earliest included comparison can change the rank. Older values cannot.
    p = list(falling(1))
    p[-151] = D("3.99999999999999999999999999999999999999999999")
    p[-157] = D(10000)
    with localcontext() as ctx:
        ctx.prec = 3
        check(choose({**base, a: p})["lowest"] == 0)
    p[-151] = D("4.00000000000000000000000000000000000000000001")
    check(choose({**base, a: p})["lowest"] == 1)
    # Huge and tiny exponents must preserve both rank and equality.
    for exponent in (500000, -500000, 999999999999999990, -999999999999999990):
        unusual = [D(f"{x}E{exponent}") for x in falling(5)]
        check(choose({**base, a: unusual})["lowest"] == 5)
    # The nominee itself can contribute to the 24-hour count despite its six-hour decline.
    p = list(falling(0))
    p[-25] = D("0.9")
    check(choose({**base, names[0]: flat, a: p})["symbol"] == a)
    for malformed in ({}, {**base, "OTHER": flat}, {**base, b: flat[1:]},
                      {**base, a: (*flat, D(2))}, {**base, a: (D(0), *flat[1:])},
                      {**base, a: (D("NaN"), *flat[1:])}, {**base, a: (D("Infinity"), *flat[1:])}):
        try:
            choose(malformed)
        except ValueError:
            check(True)
        else:
            raise AssertionError("Accepted malformed history")
    return checked
