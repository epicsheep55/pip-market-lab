"""Pure receipt arithmetic. Results are (integer deadline test, underlying clock order)."""
from math import inf, nextafter


def collision(ms):
    """Can adjacent seconds give the same integral binary64 product in this epoch?"""
    x = ms / 1000
    return x * 1000 == ms and any(nextafter(x, side) * 1000 == ms for side in (-inf, inf))


def bracket(complete=None, now_ms=None, fresh_until_ms=None):
    """Only compare a positive completion count and two clocks from the same receipt."""
    n, d = now_ms, fresh_until_ms
    if any(x is not None and (type(x) is not int or x < 0) for x in (complete, n, d)):
        return "invalid", "invalid"
    if n == 0 or (complete == 0 and d not in (0, None)) or (complete and d == 0):
        return "invalid", "invalid"
    if complete == 0:
        return "no_pair", "no_pair"
    if None in (complete, n, d):
        return "unknown", "unknown"
    if max(n, d) >= 2**53:
        return "invalid", "invalid"
    if n < d:
        return "fresh", "fresh"
    if n == d:
        return "fresh", "ambiguous" if collision(d) else "fresh"
    return "expired", "ambiguous" if n == d + 1 else "expired"
