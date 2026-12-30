"""Independent exact signed impact reading. No side effects or app imports."""
from decimal import Decimal


def _legacy(text):
    """Validate a bounded ASCII ratio and shift its exponent exactly two places."""
    if type(text) is not str or not 1 <= len(text) <= 40 or not text.isascii():
        return None
    body, sep, power = text.removeprefix("-").lower().partition("e")
    if sep:
        digits = power[1:] if power.startswith(("+", "-")) else power
        if not 1 <= len(digits) <= 3 or not digits.isdigit():
            return None
    whole, dot, frac = body.partition(".")
    if not whole.isdigit() or (dot and not frac.isdigit()):
        return None
    sign, digits, exponent = Decimal(text).as_tuple()
    return Decimal((sign, digits, exponent + 2))


def _v2(value):
    if type(value) is Decimal:
        return value
    if type(value) is int and -100 <= value <= 100:
        return Decimal(value)
    return None


def measure(data):
    """Supply fractional JSON numbers as Decimal. A present V2 field owns the result."""
    if type(data) is not dict:
        return dict(source=None, signed_pct=None, kind="invalid")
    if "priceImpact" in data:
        source = "priceImpact"
        value = _v2(data[source])
    elif "priceImpactPct" in data:
        source = "priceImpactPct"
        value = _legacy(data[source])
    else:
        return dict(source=None, signed_pct=None, kind="missing")
    if value is None or not value.is_finite() or value.copy_abs() > 100:
        return dict(source=source, signed_pct=None, kind="invalid")
    magnitude = value.copy_abs()
    kind = "above" if magnitude > 1 else "boundary" if magnitude == 1 else "below"
    return dict(source=source, signed_pct=value, kind=kind)
