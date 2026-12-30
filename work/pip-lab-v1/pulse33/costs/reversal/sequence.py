"""Order-only diagnostic on the verified sequence, with cash in USD cents."""

from fractions import Fraction
from hashlib import sha256
from math import prod


OPEN = 4_000_000
HASH = "7e3a2cfb232a52a044136b2b6091d6336751b2434e2551c1f42e536b6b82da6f"


def _fee(gross):
    return 100 + (gross + 1999) // 2000


def _path(factors, bill):
    entry = (OPEN - 100) * 2000 // 2001
    idle = OPEN - entry - _fee(entry)
    assert idle >= 0 and entry + 1 + _fee(entry + 1) > OPEN
    held = Fraction(entry)
    partial = 0
    if bill:
        partial = bill + 100
        while partial - _fee(partial) < bill:
            partial += 1
        assert partial - _fee(partial) == bill
    for m, factor in enumerate(factors, 1):
        held *= factor
        if m == len(factors) or held < partial:
            gross = int(held)
            cash = idle + gross - _fee(gross)
            return (m, cash - bill) if cash >= bill else (m - 1, cash)
        held -= partial
    raise ValueError("empty path")


def run(marks):
    canonical = "".join(f"{d},{v}\n" for d, v in marks).encode("ascii")
    if len(marks) != 139 or sha256(canonical).hexdigest() != HASH:
        raise ValueError("unexpected monthly sequence")
    values = [Fraction(v) for _, v in marks]
    factors = [nxt / prev for prev, nxt in zip(values, values[1:])]
    reverse = factors[::-1]
    assert prod(factors) == prod(reverse) == values[-1] / values[0]
    cash = _path(factors, 0)
    assert cash == _path(reverse, 0) == (138, 7_508_499)
    result = {"months": len(factors), "no_bill_both_cents": cash[1]}
    for name, path, bill in (("actual", factors, 17_780), ("reverse", reverse, 17_780),
                             ("next", factors, 17_781)):
        count, residual = _path(path, bill)
        result[name + "_payments"] = count
        result[name + "_residual_cents"] = residual
        result[name + "_difference_cents"] = residual - OPEN
    return result
