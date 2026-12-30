"""Bounds for a whole-second health timestamp and optional enclosing observations."""
from decimal import Decimal


def seconds(value):
    if type(value) not in (int, float, Decimal):
        raise ValueError("Expected a numeric second")
    n = Decimal(str(value))
    if not n.is_finite() or n <= 0:
        raise ValueError("Invalid timestamp")
    return n


def checked_window(before=None, checked_at=None, after=None, at=None):
    """Return (inclusive lower, upper, upper included), or None if unbounded."""
    lows = [seconds(t) for t in (at, before) if t is not None]
    high = seconds(after) if after is not None else None
    closed = True
    if checked_at is not None:
        if type(checked_at) is not int:
            raise ValueError("Expected a whole-second health timestamp")
        k = seconds(checked_at)
        lows.append(k)
        if high is None or k + 1 <= high:
            high, closed = k + 1, False
    if not lows or high is None:
        return None
    low = max(lows)
    if low > high or (low == high and not closed):
        raise ValueError("Disjoint observation clocks")
    return low, high, closed


def at_check(window, deadline):
    """Use only for a confirmed pair with an absolute expiry measured in seconds."""
    if window is None or deadline is None:
        return "unknown"
    low, high, _ = window
    end = seconds(deadline)
    return "fresh" if end >= high else "expired" if end < low else "ambiguous"
