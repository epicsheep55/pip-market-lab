"""Whole-lot restoration witnesses for a common spot at par and 75 bps."""

from fractions import Fraction


def _minimum(quoted):
    return quoted - 3 * quoted // 400


def _first_quote(required):
    # ceil(397 q / 400) >= required iff 397 q > 400 (required - 1).
    return 400 * (required - 1) // 397 + 1


def tests(upper, paired) -> int:
    calls = 0

    def examine(p, n, q, spot, *, allowed=True):
        nonlocal calls
        m, back = _minimum(n), _minimum(q)
        terms = dict(size=p, bps=75, buy_out=n, buy_min=m, sell_in=m,
                     sell_out=q, sell_min=back)
        calls += 1
        try:
            result = paired(terms, 20_000, "1", "1", spot)
        except ValueError:
            if allowed:
                raise
            return None
        if not allowed:
            raise AssertionError(("excess sale quote", p, n, q))
        if (result["fees"] != 40_000 or result["restore"] != p + 40_000
                or result["meets"] is not (20 * (back - 40_000) >= 19 * p)):
            raise AssertionError(("wrong modeled terms", p, n, q))
        return back - result["restore"]

    for p, top in ((750_000, 789_708), (820_000, 863_414)):
        maximum_quote = 10609 * p // 10000
        need = _first_quote(p + 40_000)
        calls += 1
        if upper(p) != top or _minimum(maximum_quote) != top:
            raise AssertionError("unconditional ceiling changed")
        if p == 750_000:
            assert need == 795_969 > maximum_quote
        else:
            assert need == 866_498 and maximum_quote - need == 3440
            # For k=floor(3n/400)>=2, k/n>3k/(400(k+1))>=1/200.
            # Beyond the enumerated first two regimes this rules out all n.
            assert 199 * maximum_quote < 200 * need
        feasible = set()
        for n in range(1, 268):
            m = _minimum(n)
            spot = Fraction(103 * p, 100 * n)
            q = maximum_quote * m // n
            slack = examine(p, n, q, spot)
            if slack >= 0:
                feasible.add(n)
            if n in (133, 134, 252, 253, 266, 267):
                examine(p, n, q + 1, spot, allowed=False)
        expected = set() if p == 750_000 else set(range(1, 134)) | set(range(253, 267))
        if feasible != expected:
            raise AssertionError(("wrong restoration set", p, feasible ^ expected))

    # Finite decimal witnesses avoid relying on an infinitely precise spot.
    # Changes of +1 total and +1 per side are accounting sensitivities only.
    assert examine(820_000, 266, 866_667, Fraction("3175.187")) == 167
    assert examine(820_000, 253, 866_498, Fraction("3338.339")) == 0
    near = examine(820_000, 253, 866_499, Fraction("3338.339"))
    assert (near, near - 1, near - 2) == (1, 0, -1)
    gap = examine(750_000, 125, 795_675, 6180)
    assert (gap, gap - 1, gap - 2) == (-292, -293, -294)
    assert (789_708 - 750_000) // 2 == 19_854
    return calls
