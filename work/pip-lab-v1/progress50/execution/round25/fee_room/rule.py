"""Offline quote threshold projection. Amounts are already normalized integers."""
from decimal import Decimal
import re


def _impact_ok(value, screen):
    if screen and type(value) in (int, float):
        # V2 priceImpact is already in percentage points.
        return -100 <= value <= 100 and Decimal(str(value)).copy_abs() <= Decimal(1)
    # The older string priceImpactPct is a fraction on either path.
    if type(value) is not str or not 1 <= len(value) <= (40 if screen else 36):
        return False
    pattern = r"-?[0-9]+(?:\.[0-9]+)?"
    if screen:
        pattern += r"(?:[eE][+-]?[0-9]{1,3})?"
    return bool(re.fullmatch(pattern, value)) and Decimal(value).copy_abs() <= Decimal(".01")


def _threshold_ok(out, minimum, slip, screen):
    if screen:
        return (abs(minimum * 10000 - out * (10000 - slip)) < 10000
                and minimum * 10000 >= out * 9925)
    return minimum == (out * 9925 + 9999) // 10000


def check(x):
    if type(x) is not dict:
        return ("quote_shape",)
    profile = x.get("profile")
    if type(profile) is not str or profile not in ("screen74", "rehearsal75"):
        return ("quote_profile",)
    screen = profile == "screen74"
    errors = []
    for side in ("buy", "sale"):
        q = x.get(side)
        if type(q) is not dict:
            errors.append(side + "_quote_missing")
            continue
        slip = q.get("slippage_bps")
        slip_ok = type(slip) is int and (0 <= slip <= 75 if screen else slip == 75)
        if not slip_ok:
            errors.append(side + "_slippage")
        out, minimum = q.get("output_raw"), q.get("minimum_raw")
        if not (type(out) is int and type(minimum) is int
                and 0 < minimum <= out < 2**64) or (
                slip_ok and not _threshold_ok(out, minimum, slip, screen)):
            errors.append(side + "_threshold")
        if not _impact_ok(q.get("impact_pct"), screen):
            errors.append(side + "_impact")
    return tuple(errors)
