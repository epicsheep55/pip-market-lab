"""Pure, single-book hypothetical sales. No market calls or inventory valuation."""
from fractions import Fraction
from math import ceil, floor
import re


def _read(value, *, allow_zero=False):
    if type(value) is not str or not re.fullmatch(r"(?:[0-9]{1,30}(?:\.[0-9]{1,30})?|\.[0-9]{1,30})", value):
        raise ValueError("decimal_text")
    number = Fraction(value)
    if not allow_zero and number == 0:
        raise ValueError("positive_required")
    return number


def _exact(number):
    """Render a nonnegative finite base-ten fraction exactly."""
    integer, rem = divmod(number.numerator, number.denominator)
    digits = ""
    while rem:
        digit, rem = divmod(rem * 10, number.denominator)
        digits += str(digit)
    return str(integer) + ("." + digits if digits else "")


def _fixed(units, digits):
    integer, tail = divmod(units, 10**digits)
    return f"{integer}.{tail:0{digits}d}"


def sweep(bids, *, quantity, step, fee_bps, minimum="10", top_only=False):
    """Use only displayed whole increments within 100 bps of the first bid."""
    lot = _read(quantity, allow_zero=True)
    increment = _read(step)
    threshold = _read(minimum)
    if threshold < 1 or type(fee_bps) is not int or fee_bps not in (60, 120):
        raise ValueError("minimum_or_fee")
    if type(bids) is not list or type(top_only) is not bool:
        raise ValueError("book_or_mode")
    levels = []
    for pair in bids:
        if type(pair) is not list or len(pair) != 2:
            raise ValueError("level")
        price, size = map(_read, pair)
        if levels and price >= levels[-1][0]:
            raise ValueError("not_strictly_descending")
        levels.append((price, size))
    empty = dict(status="open", quantity=_exact(lot), sold="0", residual=_exact(lot),
                 gross=None, fee=None, proceeds=None, levels_used=0, worst_bid=None,
                 weighted_impact_bps=None, cap_ok=False)
    if not lot:
        return dict(empty, reason="zero_quantity")
    if not levels:
        return dict(empty, reason="no_bids")
    best = levels[0][0]
    units_left = lot // increment
    gross = Fraction(0)
    used = 0
    worst = None
    reason = "depth"
    for price, size in (levels[:1] if top_only else levels):
        if units_left == 0:
            break
        if 100 * price < 99 * best:
            reason = "impact_limit"
            break
        units = min(units_left, size // increment)
        if units:
            gross += price * units * increment
            units_left -= units
            worst = price
            used += 1
    if not used:
        return dict(empty, reason=reason if reason == "impact_limit" else "no_whole_units")
    if gross < threshold:
        return dict(empty, reason="minimum")
    sold = (lot // increment - units_left) * increment
    residual = lot - sold
    impact = 10_000 * (best * sold - gross) / (best * sold)
    if not (0 <= impact <= 100 and 100 * worst >= 99 * best):
        return dict(empty, reason="impact_limit")
    fees = gross * fee_bps / 10_000
    if units_left == 0:
        reason = "increment" if residual else "complete"
    return dict(status="partial" if residual else "closed", reason=reason,
                quantity=_exact(lot), sold=_exact(sold), residual=_exact(residual),
                gross=_exact(gross), fee=_exact(fees),
                proceeds=_fixed(floor((gross - fees) * 100), 2),
                levels_used=used, worst_bid=_exact(worst),
                weighted_impact_bps=_fixed(ceil(impact * 1_000_000), 6), cap_ok=True)
