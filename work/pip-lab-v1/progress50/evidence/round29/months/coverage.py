"""Validate clock coverage for a supplied snapshot without sorting or filtering."""

_MAX_MS = 2**53 - 1
_EDGE_MS = 90_000
_GAP_MS = 120_000


def _clock(record, key):
    if not isinstance(record, dict):
        raise ValueError("Expected an object with a clock")
    value = record.get(key)
    if type(value) is not int or not 1 <= value <= _MAX_MS:
        raise ValueError(f"{key} must be a positive safe integer in milliseconds")
    return value


def validate(snapshot):
    """Require coverage of [start_ms, end_ms) in the supplied observation order.

    The capture may coincide with the end. Tied observations are valid. This
    checks the supplied timeline only and cannot detect omitted source records.
    """
    start = _clock(snapshot, "start_ms")
    end = _clock(snapshot, "end_ms")
    captured = _clock(snapshot, "captured_ms")
    if not start < end <= captured:
        raise ValueError("Expected start_ms < end_ms <= captured_ms")
    rows = snapshot.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty observation list")
    previous = None
    for row in rows:
        at = _clock(row, "at_ms")
        if not start <= at < end:
            raise ValueError("Observation outside the half-open interval")
        if previous is None:
            if at - start > _EDGE_MS:
                raise ValueError("First observation more than 90 seconds after start")
        elif not 0 <= at - previous <= _GAP_MS:
            raise ValueError("Observation time decreased or gap exceeded 120 seconds")
        previous = at
    if end - previous > _EDGE_MS:
        raise ValueError("Last observation more than 90 seconds before end")
