"""Independent PIP-226 ceiling. No market observations or strategy outputs."""
from math import isfinite
from fractions import Fraction


def _validate(seq, single):
    if type(seq) is not tuple or len(seq) < 13 or (single and len(seq) != 13):
        raise ValueError('need a tuple with thirteen closes per year')
    if any(type(x) is not float or not isfinite(x) or x <= 0 for x in seq):
        raise ValueError('need finite positive floats')


def _terminal(seq):
    # States are alternative allocations of one balance, not additive holdings.
    cash = Fraction(40000)
    units = cash / Fraction(seq[0])
    for number in seq[1:]:
        price = Fraction(number)
        cash, units = max(cash, units * price), max(units, cash / price)
    return cash


def upper_bound(closes):
    _validate(closes, True)
    return _terminal(closes)


def rolling(closes):
    _validate(closes, False)
    return tuple(_terminal(closes[j:j + 13]) for j in range(len(closes)-12))
