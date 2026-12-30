"""PIP-441. Validate a recorded research request against its own UTC window."""

from datetime import datetime
import re


_FIELDS = ("observed_at", "requested_at", "expires_at")
_UTC = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|\+00:00)"
)


def valid(job: dict) -> bool:
    """Check [observation, expiry) using only the request's stated instant.

    Require an explicit UTC indicator and whole seconds or 1–6 fractional
    digits. Refuse unknown offsets (-00:00) and sub-microsecond precision
    before datetime.fromisoformat can silently erase those distinctions.
    This says nothing about whether the observation is still current today.
    """
    if type(job) is not dict:
        return False
    stamps = tuple(job.get(key) for key in _FIELDS)
    if any(type(stamp) is not str or _UTC.fullmatch(stamp) is None for stamp in stamps):
        return False
    try:
        observed, requested, expires = map(datetime.fromisoformat, stamps)
    except ValueError:
        return False
    return observed <= requested < expires


def self_test() -> dict:
    """Exercise the half-open interval and challenge all three parser inputs."""
    counts = {"accepted": 0, "rejected": 0}

    def check(job, expected):
        if valid(job) is not expected:
            raise AssertionError(f"unexpected time decision for fixture {job!r}")
        counts["accepted" if expected else "rejected"] += 1

    start = "2024-02-29T23:59:59.999999Z"
    request = "2024-03-01T00:00:00+00:00"
    end = "2024-03-01T00:00:00.000001Z"
    base = dict(zip(_FIELDS, (start, request, end)))
    check(base, True)
    check(dict(base, observed_at="2024-03-01T00:00:00.0Z"), True)
    check(dict(base, requested_at=start), True)
    check(dict(base, requested_at=end), False)  # inclusive expiry would leak
    check(dict(base, requested_at="2024-03-01T00:00:00.000002Z"), False)
    check(dict(base, observed_at=end), False)
    check(dict(base, observed_at=request, expires_at=request), False)
    check(dict(base, expires_at=start), False)
    for digits in range(1, 7):
        check(dict(base, requested_at="2024-03-01T00:00:00." + "0" * digits + "Z"), True)

    # Each malformed value replaces a field in an otherwise good job. The
    # extra observation digit below would falsely appear equal to the request
    # if a permissive parser silently truncated it to microseconds.
    malformed = (
        None, False, 0, 0.0, [], {}, b"2024-03-01T00:00:00Z",
        datetime.fromisoformat(request), "", "2024-03-01", "2024-03-01T00:00:00",
        "2024-03-01T00:00:00+01:00", "2024-03-01T00:00:00-00:00",
        "2024-03-01T00:00:00+00:00:00.1", "2024-03-01T00:00:00.0000001Z",
        "2024-03-01T00:00:00.Z", "2024-03-01T00:00:00,000Z",
        "2024-03-01T00:00:00z", "2024-03-01T00:00Z",
        "2024-03-01 00:00:00Z", "20240301T000000Z", "2024-03-01T00:00:00Z\n",
        " 2024-03-01T00:00:00Z", "2024-02-30T00:00:00Z",
        "0000-01-01T00:00:00Z", "2024-02-29T24:00:00Z", "2024-02-29T23:59:60Z",
    )
    for field in _FIELDS:
        check({key: value for key, value in base.items() if key != field}, False)
        for value in malformed:
            check({**base, field: value}, False)
    for invalid in (None, False, (), [], "", {}):
        check(invalid, False)
    return counts


if __name__ == "__main__":
    print(self_test())
