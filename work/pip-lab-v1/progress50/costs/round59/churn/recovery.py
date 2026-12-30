"""Whole-lamport recovery limits for a hypothetical later cash comparison.

Only the incremental deposit can return. Neither a release nor a closure fee
is asserted to exist. These bounds do not change any earlier opening check.
"""
from fractions import Fraction as F
from math import ceil, floor


def evaluate(c):
    """Minimum free recovery and maximum separate charge after full recovery."""
    if (type(c) is not dict
            or any(type(c.get(k)) is not int or c[k] < 0
                   for k in ("principal", "back", "entry", "exit", "rent"))
            or c["principal"] == 0
            or any(type(c.get(k)) is not F or c[k] <= 0 for k in ("sol", "usdc"))):
        raise ValueError("explicit whole amounts and positive exact rates required")
    unit = c["sol"] / 1000
    proceeds = c["back"] * min(F(1), c["usdc"])
    debit = c["principal"] * max(F(1), c["usdc"])
    # In lamports after full release, R cancels once and each network fee remains.
    surplus = (proceeds - debit) / unit - c["entry"] - c["exit"]
    if surplus < 0:
        return dict(min_return=None, close_max=None, close_gain_max=None)
    return dict(min_return=max(0, ceil(c["rent"] - surplus)),
                close_max=floor(surplus),
                close_gain_max=ceil(surplus) - 1 if surplus > 0 else None)


def tests():
    """Invented costs and rates. Check thresholds against direct cash changes."""
    count = 0
    base = dict(principal=500_000, entry=50_000, exit=50_000, rent=100,
                sol=F(50), usdc=F(1))

    def verify(back, expected, **changes):
        nonlocal count
        c = dict(base, back=back, **changes)
        result = evaluate(c)
        actual = tuple(result[k] for k in ("min_return", "close_max", "close_gain_max"))
        if actual != expected or any(n is not None and type(n) is not int for n in actual):
            raise AssertionError((actual, expected))
        count += 1
        unit = c["sol"] / 1000
        paid = max(c["principal"], c["principal"] * c["usdc"]) + (c["entry"] + c["rent"]) * unit
        collected = min(back, back * c["usdc"]) - c["exit"] * unit

        def cash(recovered, charge):
            return collected - paid + recovered * unit - charge * unit

        minimum, flat, gain = actual
        full = c["rent"]
        if minimum is None:
            if cash(full, 0) >= 0:
                raise AssertionError("full free release would suffice")
            count += 1
            return
        if not 0 <= minimum <= full or cash(minimum, 0) < 0:
            raise AssertionError("invalid minimum release")
        if minimum and cash(minimum - 1, 0) >= 0:
            raise AssertionError("one less lamport also suffices")
        if not cash(full, flat) >= 0 > cash(full, flat + 1):
            raise AssertionError("nonloss fee boundary")
        if gain is None:
            if cash(full, 0) > 0:
                raise AssertionError("a gain remains with free release")
        elif not cash(full, gain) > 0 >= cash(full, gain + 1):
            raise AssertionError("strict gain fee boundary")
        count += 3 + int(minimum > 0)

    verify(504_999, (None, None, None))
    verify(505_000, (100, 0, None))
    verify(505_001, (80, 20, 19))
    verify(505_005, (0, 100, 99))
    verify(505_006, (0, 120, 119))
    verify(505_000, (0, 0, None), rent=0)
    verify(506_001, (85, 16, 16), sol=F(60), rent=101)
    verify(505_506, (91, 9, 9), usdc=F(999, 1000))
    verify(506_000, (100, 0, None), usdc=F(1002, 1000))
    verify(505_001, (100, 0, 0), usdc=F(100_000_199, 100_000_000))
    verify(505_000, (None, None, None), usdc=F(99_999_999, 100_000_000))
    for bad in (dict(entry=None), dict(exit=True), dict(rent=-1), dict(usdc=F(0)),
                dict(sol=50), dict(back=None), dict(principal=0)):
        try:
            evaluate({**base, "back": 505_000, **bad})
        except ValueError:
            count += 1
        else:
            raise AssertionError("unknown or malformed input accepted")
    return count
