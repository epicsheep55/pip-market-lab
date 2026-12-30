"""Offline quantity consistency only. This module cannot validate or authorize a trade."""
from typing import NamedTuple

U64_MAX = 2**64 - 1
REQUEST = 74
BASIS = 10_000


class QuoteNumbers(NamedTuple):
    units_in: str
    expected: str
    minimum: str
    reported_bps: int


def parse_units(value):
    if (type(value) is str and 1 <= len(value) <= 20 and value.isascii()
            and value.isdecimal() and value[0] != "0"):
        amount = int(value)
        if amount <= U64_MAX:
            return amount
    return None


def meets_both(expected, minimum, rate):
    """Domain-checked integer inputs only. No float conversion or rounding to pass."""
    if (type(rate) is not int or not 0 <= rate <= REQUEST
            or type(expected) is not int or type(minimum) is not int
            or not 1 <= minimum <= expected <= U64_MAX):
        return False
    product = expected * (BASIS - rate)
    # Strictly less than one unit away, capped by the tighter profile.
    lower = max(product // BASIS, (expected * (BASIS - REQUEST) + BASIS - 1) // BASIS)
    return lower <= minimum <= (product + BASIS - 1) // BASIS


def leg_issue(part):
    if type(part) is not QuoteNumbers:
        return "shape"
    units, expected, minimum = map(parse_units, part[:3])
    if None in (units, expected, minimum):
        return "raw"
    if type(part.reported_bps) is not int or not 0 <= part.reported_bps <= REQUEST:
        return "reported_rate"
    if not meets_both(expected, minimum, part.reported_bps):
        return "minimum"
    return None


def pair_issues(buy, sale):
    """Fixed hypothetical 500,000 micro-USDC. An empty tuple is NOT price evidence."""
    issues = []
    for name, leg in (("buy", buy), ("sale", sale)):
        problem = leg_issue(leg)
        if problem:
            issues.append(name + "_" + problem)
    if not issues:
        if buy.units_in != "500000":
            issues.append("principal")
        if sale.units_in != buy.minimum:
            issues.append("different_units")
    return tuple(issues)
