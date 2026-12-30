"""Expected New York equity session dates, 1995 through 2026. Half days count."""
from datetime import date, timedelta

FIRST = date(1995, 1, 1)
LAST = date(2026, 12, 31)
_ONE_DAY = timedelta(days=1)
_EXTRA_CLOSURES = frozenset({
    date(2001, 9, 11), date(2001, 9, 12), date(2001, 9, 13), date(2001, 9, 14),
    date(2004, 6, 11),  # Reagan
    date(2007, 1, 2),   # Ford
    date(2012, 10, 29), date(2012, 10, 30),  # Sandy
    date(2018, 12, 5),  # G. H. W. Bush
    date(2025, 1, 9),   # Carter
})


def _good_friday(year: int) -> date:
    """Gregorian computus, limited to the module's supported years."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    shift = (32 + 2 * e + 2 * i - h - k) % 7
    correction = (a + 11 * h + 22 * shift) // 451
    month, day = divmod(h + shift - 7 * correction + 114, 31)
    return date(year, month, day + 1) - timedelta(days=2)


def _observed(day: date) -> date:
    if day.weekday() == 5:
        return day - _ONE_DAY
    if day.weekday() == 6:
        return day + _ONE_DAY
    return day


def _on_or_after(day: date, weekday: int) -> date:
    return day + timedelta(days=(weekday - day.weekday()) % 7)


def _holidays(year: int) -> set[date]:
    # A Saturday January 1 does not close the previous year's final Friday.
    new_year = date(year, 1, 1)
    closed = {
        new_year + _ONE_DAY if new_year.weekday() == 6 else new_year,
        _on_or_after(date(year, 2, 15), 0),   # Third Monday
        _good_friday(year),
        _on_or_after(date(year, 5, 25), 0),   # Last Monday
        _observed(date(year, 7, 4)),
        _on_or_after(date(year, 9, 1), 0),    # First Monday
        _on_or_after(date(year, 11, 22), 3),  # Fourth Thursday
        _observed(date(year, 12, 25)),
    }
    if year >= 1998:
        closed.add(_on_or_after(date(year, 1, 15), 0))
    if year >= 2022:
        closed.add(_observed(date(year, 6, 19)))
    return closed


def sessions(start: date, end: date) -> tuple[date, ...]:
    """List expected daily US equity sessions in [start, end], including half days."""
    if type(start) is not date or type(end) is not date or not FIRST <= start <= end <= LAST:
        raise ValueError("Use ordered date objects within 1995 through 2026")
    excluded = set(_EXTRA_CLOSURES)
    for year in range(start.year, end.year + 1):
        excluded.update(_holidays(year))
    days = (start + timedelta(days=i) for i in range((end - start).days + 1))
    return tuple(day for day in days if day.weekday() < 5 and day not in excluded)


def require_complete(dates) -> None:
    """Reject empty, missing, duplicate, unsorted or non-session dates within a supplied span.

    Check the requested first and last dates separately. An absent endpoint cannot
    be discovered from the supplied dates alone.
    """
    try:
        supplied = tuple(dates)
    except TypeError as exc:
        raise ValueError("Expected session dates") from exc
    if not supplied or any(type(d) is not date for d in supplied):
        raise ValueError("Expected a nonempty sequence of date objects")
    expected = sessions(supplied[0], supplied[-1])
    if supplied != expected:
        mismatch = next((i for i, (a, b) in enumerate(zip(supplied, expected)) if a != b),
                        min(len(supplied), len(expected)))
        want = expected[mismatch].isoformat() if mismatch < len(expected) else "end"
        got = supplied[mismatch].isoformat() if mismatch < len(supplied) else "end"
        raise ValueError(f"Session {mismatch + 1} expected {want}, observed {got}")
