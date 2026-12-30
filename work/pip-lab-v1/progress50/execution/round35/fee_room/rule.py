"""Offline proposal for each /order leg, after unique-key Decimal JSON decoding."""
from decimal import Decimal
import re


def check(data, side):
    """Return all fixed hold reasons for one leg. No quote values in reasons."""
    if type(side) is not str or side not in ("buy", "sale"):
        return ("invalid_side",)
    prefix = side + "_impact_"
    if type(data) is not dict or any(type(k) is not str for k in data):
        return (prefix + "shape",)
    if "priceImpact" not in data and "priceImpactPct" not in data:
        return (prefix + "missing",)
    errors = []
    current = legacy = None
    if "priceImpact" in data:
        value = data["priceImpact"]
        if type(value) is float:
            errors.append(prefix + "precision")
        elif type(value) not in (int, Decimal) or not Decimal(value).is_finite():
            errors.append(prefix + "current_invalid")
        else:
            current = Decimal(value)
            if current.copy_abs() > 1:
                errors.append(prefix + "current_limit")
    if "priceImpactPct" in data:
        text = data["priceImpactPct"]
        if not (type(text) is str and 0 < len(text) <= 40 and
                re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?", text)):
            errors.append(prefix + "legacy_invalid")
        else:
            # Shift the exponent exactly, independent of ambient rounding.
            sign, digits, exponent = Decimal(text).as_tuple()
            legacy = Decimal((sign, digits, exponent + 2))
            if legacy.copy_abs() > 1:
                errors.append(prefix + "legacy_limit")
    if current is not None and legacy is not None and current != legacy:
        errors.append(prefix + "conflict")
    return tuple(errors)
