"""Time annotations for one original review and the preceding same-key review."""
from decimal import Context, Decimal
from math import isfinite


def _time(value):
    if type(value) not in (int, float) or value <= 0 or (type(value) is float and not isfinite(value)):
        raise ValueError("Expected positive, finite UTC seconds")
    return Decimal(str(value)) if type(value) is float else Decimal(value)


def _read(row):
    if not isinstance(row, dict) or not {"at", "migration_at", "cycle"} <= row.keys():
        raise ValueError("Missing timing fields")
    if type(row["cycle"]) is not int or row["cycle"] <= 0:
        raise ValueError("Expected a positive integer cycle")
    evidence = row["migration_at"]
    return _time(row["at"]), None if evidence is None else _time(evidence), row["cycle"]


def _delta(a, b):
    # Retain all decimal places regardless of the caller's precision.
    digits = max(a.adjusted(), b.adjusted()) - min(a.as_tuple().exponent, b.as_tuple().exponent) + 2
    return Context(prec=digits).subtract(a, b)


def _plain(number):
    if number is None:
        return None
    value = format(number, "f")
    return value.rstrip("0").rstrip(".") if "." in value else value


def clocks(previous, row):
    """Preserve source clocks. A negative age exposes future, unverified evidence.

    The caller selects the prior visit for the same market and principal.
    Advancing a timestamp alone does not verify any evidence.
    """
    at, migration, cycle = _read(row)
    age_s = None if migration is None else _delta(at, migration)
    age = "unknown" if age_s is None or age_s < 0 else "fresh" if age_s <= 90 else "stale"
    elapsed = missed = None
    gap = advanced = False
    if previous is not None:
        prev_at, prev_migration, prev_cycle = _read(previous)
        if prev_at > at or prev_cycle > cycle:
            raise ValueError("Previous review out of order")
        elapsed = _delta(at, prev_at)
        missed = max(0, cycle - prev_cycle - 1)
        gap = cycle != prev_cycle + 1 or elapsed > 120
        advanced = prev_migration is not None and migration is not None and migration > prev_migration
    return dict(at=row["at"], migration_at=row["migration_at"], age=age,
                age_s=_plain(age_s), elapsed_s=_plain(elapsed),
                cycle_gap=missed, gap=gap, advanced=advanced)
