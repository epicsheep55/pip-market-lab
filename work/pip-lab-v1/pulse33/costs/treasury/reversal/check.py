"""Check only a retained failure and invented schedules. No auction inputs."""

from datetime import date, timedelta
import re


# Specific US holiday stresses for these fixtures, not an official auction calendar.
HOLIDAYS = {"2025-10-13", "2025-11-11", "2025-11-27", "2025-12-25",
            "2026-01-01", "2026-01-19"}


def _date(stamp):
    if type(stamp) is not str:
        raise ValueError("date missing")
    day = date.fromisoformat(stamp)
    if day.isoformat() != stamp or day.weekday() >= 5 or stamp in HOLIDAYS:
        raise ValueError("unexpected calendar date")
    return day


def _schedule(rows):
    """Synthetic acceptance window 27–29 days. Never change a supplied date."""
    previous = locked = date.min
    accepted = []
    for term, a, i, m in rows:
        auction, issue, maturity = map(_date, (a, i, m))
        if term != "4-Week" or not "2025-10-01" <= a <= "2025-12-31":
            raise ValueError("out of scope")
        if not previous < auction < issue < maturity or not 27 <= (maturity - issue).days <= 29:
            raise ValueError("chronology")
        previous = auction
        if auction > locked:
            accepted.append((a, m))
            locked = maturity
    return accepted


def _undated(value):
    if isinstance(value, dict):
        for key, item in value.items():
            assert not key.endswith(("_date", "_dates")) and key not in ("date", "dates", "schedule")
            _undated(key)
            _undated(item)
    elif isinstance(value, list):
        for item in value:
            _undated(item)
    elif isinstance(value, str):
        assert not re.search(r"\d{4}-\d{2}-\d{2}", value)


def check(result):
    assert result["source"]["http"] == 503 and result["historical"] is None
    for key in ("observations", "dated_purchases", "orders"):
        assert type(result[key]) is int and result[key] == 0
    _undated(result["illustration"]["cases"])
    first = ("4-Week", "2025-10-09", "2025-10-14", "2025-11-12")
    same = ("4-Week", "2025-11-12", "2025-11-18", "2025-12-16")
    next_day = ("4-Week", "2025-11-13", "2025-11-19", "2025-12-16")
    early = ("4-Week", "2025-11-26", "2025-12-02", "2025-12-30")
    last = ("4-Week", "2025-12-18", "2025-12-23", "2026-01-20")
    naive = _date(first[2]) + timedelta(days=28)
    assert naive.isoformat() == "2025-11-11" and naive < _date(same[1]) == _date(first[3])
    assert _schedule([first, same, next_day, early, last]) == [
        (first[1], first[3]), (next_day[1], next_day[3]), (last[1], last[3])]
    assert _schedule([first, same]) == [(first[1], first[3])]
    assert _schedule([early]) == [(early[1], early[3])]
    invalid = [
        (*first[:3], "2025-11-11"),                       # holiday maturity
        (early[0], "2025-11-27", *early[2:]),             # Thanksgiving auction
        (first[0], first[1], "2025-10-12", "2025-11-10"), # weekend issue, 29 days
        (first[0], first[2], first[2], first[3]),         # auction at issue
        (*first[:3], None),                               # no maturity supplied
        ("8-Week", *first[1:]),                           # wrong stated term
        (*first[:3], "2025-12-09"),                       # excessive duration
        (first[0], "20251009", *first[2:]),               # noncanonical date
    ]
    for bad in invalid:
        try:
            _schedule([bad])
        except ValueError:
            continue
        raise AssertionError("unsupported synthetic date accepted")
    return 4 + len(invalid)  # calendar controls only
