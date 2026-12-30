"""Classify a verified one-hour history, current point last. No I/O or application imports."""
from fractions import Fraction
from math import isfinite

_FIELDS = ('top', 'largest', 'mint_disabled', 'freeze_disabled', 'safe')


def _numeric(v):
    return type(v) is int or (type(v) is float and isfinite(v))


def _within(t, end, span):
    return _numeric(t) and _numeric(end) and 0 <= end - t <= span


def category(points):
    """Preconditions include usable context, no issuer warning and a verified history."""
    if not points:
        return 'wait'
    stamp = points[-1].get('audit_at')
    readings = {}
    for row in points:
        t = row.get('audit_at')
        if not (_within(t, stamp, 3600) and _within(t, row.get('at'), 120)):
            continue
        value = tuple(row.get(k) for k in _FIELDS)
        if t in readings:
            old = readings[t]
            if old != value or any(type(x) is not type(y) for x, y in zip(old, value)):
                return 'wait'
        readings[t] = value
    if len(readings) < 3 or stamp not in readings or stamp - min(readings) < 600:
        return 'wait'

    # A failed flag outranks incomplete values within one reading. The first bad
    # reading in insertion order prevails across observations, even if audit times are unordered.
    for top, largest, *checks in readings.values():
        if any(x is False for x in checks):
            return 'authority'
        if not all(x is True for x in checks):
            return 'incomplete'
        if not (_numeric(top) and _numeric(largest) and 1e-12 <= largest <= top <= 100):
            return 'incomplete'

    # Parse the canonical decimal strings as exact fractions. Only the earliest
    # and latest audit timestamps enter the two one-sided changes.
    start = readings[min(readings)]
    end = readings[max(readings)]
    changes = [Fraction(str(end[i])) - Fraction(str(start[i])) for i in range(2)]
    mask = int(changes[0] > Fraction(1, 2)) + 2 * int(changes[1] > Fraction(1, 4))
    return ('stable', 'top', 'largest', 'both')[mask]
