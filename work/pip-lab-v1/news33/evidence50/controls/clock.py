"""Pure disclosure chronology. No source, system clock or time zone lookup."""
from datetime import UTC, date, datetime, timedelta, timezone
import re


_DAY = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"


def stamp(s):
    """Parse an exact whole-second UTC timestamp with a Gregorian date."""
    if type(s) is not str or not re.fullmatch(_DAY + r"T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", s):
        raise ValueError("expected whole UTC seconds")
    return datetime.fromisoformat(s)


def _day(s):
    if type(s) is not str or not re.fullmatch(_DAY, s):
        raise ValueError("expected a native calendar date")
    return date.fromisoformat(s)


def check(event, cutoff):
    """Validate only the four chronology fields. A missing publication time stays unknown."""
    if type(event) is not dict or not {"published_date", "published_utc", "seen_utc", "related_date"} <= event.keys():
        raise ValueError("incomplete chronology")
    if not isinstance(cutoff, datetime) or cutoff.utcoffset() is None:
        raise ValueError("cutoff must have a time zone")
    native = _day(event["published_date"])
    if event["related_date"] is not None:
        _day(event["related_date"])
    receipt = stamp(event["seen_utc"])
    if receipt > cutoff:
        raise ValueError("receipt after cutoff")
    # Subtract ordinals to avoid overflowing at years 0001 and 9999. The union
    # of local day D across UTC-12 through UTC+14 is [D-14h, D+36h).
    def seconds_from_day(t):
        return ((t.toordinal()-native.toordinal())*86400 + t.hour*3600 + t.minute*60 + t.second)

    if event["published_utc"] is None:
        if seconds_from_day(receipt) < -14*3600:
            raise ValueError("publication date impossible by receipt")
    else:
        actual = stamp(event["published_utc"])
        if actual > receipt:
            raise ValueError("publication after receipt")
        if not -14*3600 <= seconds_from_day(actual) < 36*3600:
            raise ValueError("publication instant incompatible with native date")


def proof():
    """Blind synthetic edge cases. Never query a clock or modify caller records."""
    n = 0
    def expect(ok):
        nonlocal n
        if not ok:
            raise ValueError("chronology check failed")
        n += 1

    cutoff = stamp("2028-03-01T12:00:00Z")
    base = dict(published_date="2028-02-29", published_utc=None,
                seen_utc="2028-03-01T12:00:00Z", related_date=None)

    def case(valid, event=base, limit=cutoff, **changes):
        row = dict(event, **changes)
        saved = row.copy()
        try:
            result = check(row, limit)
        except ValueError:
            expect(not valid and row == saved)
        else:
            expect(valid and result is None and row == saved)

    expect(cutoff.tzinfo is UTC)
    case(True)
    case(True, limit=cutoff.astimezone(timezone(timedelta(hours=5, minutes=30))))
    case(False, limit=cutoff.replace(tzinfo=None))
    case(False, limit=cutoff-timedelta(microseconds=1))
    case(False, limit="2028-03-01T12:00:00Z")
    case(True, seen_utc="2028-02-28T10:00:00Z", published_utc="2028-02-28T10:00:00Z")
    case(False, published_utc="2028-02-28T09:59:59Z")
    case(True, published_utc="2028-03-01T11:59:59Z")
    case(False, published_utc="2028-03-01T12:00:00Z")
    case(False, published_utc="2028-02-29T00:00:01Z", seen_utc="2028-02-29T00:00:00Z")
    case(True, seen_utc="2028-02-28T10:00:00Z")
    case(False, seen_utc="2028-02-28T09:59:59Z")
    case(True, published_date="1900-01-01", related_date="2040-12-31")
    case(True, published_date="0001-01-01", published_utc="0001-01-01T00:00:00Z")
    case(True, published_date="9999-12-31", seen_utc="9999-12-31T23:59:59Z",
         published_utc="9999-12-31T23:59:59Z", limit=stamp("9999-12-31T23:59:59Z"))
    for name in base:
        case(False, event={k: v for k, v in base.items() if k != name})
    for bad in ("2100-02-29", "0000-01-01", "2028-02-30", "2028-2-29", "20280229",
                "2028-W09-2", "2028-02-29 ", "２０２８-02-29", True, 20280229):
        case(False, published_date=bad)
        case(False, related_date=bad)
    for bad in ("2028-02-29T24:00:00Z", "2028-02-29T12:00:60Z", "2028-02-29 12:00:00Z",
                "2028-02-29T12:00:00+00:00", "2028-02-29T12:00:00.000Z",
                "2028-02-29T12:00:00z", "2028-02-29T12:00:00Z\n", "2028-02-29", False, 0):
        case(False, published_utc=bad)
        case(False, seen_utc=bad)
    return dict(checks=n, decision="The local receipt must be at or before the cutoff. "
                "A date alone supplies no publication time.",
                disproof="A native publication day can start on the preceding UTC day. "
                         "A planned related date can follow the receipt.",
                limits="Calendar plausibility alone cannot authenticate a receipt, time zone or source.")
