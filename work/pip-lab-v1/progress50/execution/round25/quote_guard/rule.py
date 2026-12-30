"""Offline timing evidence. Fractions preserve decimal text at both limits."""
from fractions import Fraction


def _seconds(value):
    if type(value) is int and value > 0:
        return Fraction(value)
    if type(value) is float and 0 < value < float("inf"):
        return Fraction(str(value))
    return None


def check(x):
    review = _seconds(x.get("at")) if type(x) is dict else None
    if review is None:
        return ("review_time",)
    errors, times = [], {}
    for side in ("buy", "sale"):
        leg = x.get(side)
        if type(leg) is not dict:
            errors.append(side + "_missing")
            continue
        stamp = _seconds(leg.get("at"))
        if stamp is None:
            errors.append(side + "_time")
        else:
            times[side] = stamp
            age = review - stamp
            if age < 0:
                errors.append(side + "_future")
            elif age > 60:
                errors.append(side + "_stale")
        if "expires_at" not in leg:
            errors.append(side + "_expiry")
        elif leg["expires_at"] is not None:
            expiry = _seconds(leg["expires_at"])
            if expiry is None:
                errors.append(side + "_expiry")
            elif expiry <= review:
                errors.append(side + "_expired")
    if len(times) == 2:
        spacing = times["sale"] - times["buy"]
        if spacing < 0:
            errors.append("sale_before_buy")
        elif spacing > 12:
            errors.append("quote_spacing")
    return tuple(errors)
