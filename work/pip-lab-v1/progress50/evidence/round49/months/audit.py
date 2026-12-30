"""Chronology of a supplied series. No scheduling, identities or data access."""
from decimal import Decimal
from fractions import Fraction
from math import isfinite


def _field(row, key):
    if not isinstance(row, dict) or key not in row:
        raise ValueError(f"Missing {key}")
    return row[key]


def _seconds(value):
    if type(value) not in (int, float) or value <= 0 or (type(value) is float and not isfinite(value)):
        raise ValueError("Expected a positive finite timestamp in seconds")
    # Exact decimal input, then exact subtraction even across widely different scales.
    return Fraction(Decimal(str(value)) if type(value) is float else value)


def _cycle(row):
    cycle = _field(row, "cycle")
    if type(cycle) is not int or cycle <= 0:
        raise ValueError("Expected a positive integer cycle")
    return cycle


def validate(rows):
    """Reject missing or repeated review indices, time reversals and bad clocks.

    Multiple reviews may share a cycle or a timestamp. A cycle gap remains
    visible in the series and prevents uninterrupted display across that gap.
    """
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected the nonempty original review list")
    prior_cycle, prior_time = 0, 0
    for index, row in enumerate(rows):
        ordinal = _field(row, "i")
        if type(ordinal) is not int or ordinal != index:
            raise ValueError("Original review indices must be consecutive from zero")
        cycle = _cycle(row)
        at = _seconds(_field(row, "at"))
        migration = _field(row, "migration_at")
        if migration is not None:
            _seconds(migration)
        if cycle < prior_cycle or at < prior_time:
            raise ValueError("Review order reversed")
        prior_cycle, prior_time = cycle, at


def age(row):
    """Only proof available at the review can be fresh or stale."""
    at = _seconds(_field(row, "at"))
    migration = _field(row, "migration_at")
    if migration is None:
        return "unknown"
    elapsed = at - _seconds(migration)
    if elapsed < 0:
        return "unknown"
    return "fresh" if elapsed <= 90 else "stale"


def uninterrupted(previous, row):
    """Compare displayed visits by cycle and time, independent of other rows."""
    elapsed = _seconds(_field(row, "at")) - _seconds(_field(previous, "at"))
    return _cycle(row) == _cycle(previous) + 1 and 0 < elapsed <= 120
