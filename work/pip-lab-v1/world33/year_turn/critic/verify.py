"""Independent, offline Nasdaq regular-session review. Only public schedule facts are inputs."""
from collections import Counter
from datetime import UTC, date, datetime, timedelta, timezone

START = date(2026, 12, 30)
UNTIL = date(2028, 1, 1)
TICK = timedelta(microseconds=1)
HOLIDAYS = frozenset(("01-01", "01-18", "02-15", "03-26", "05-31", "06-18",
                      "07-05", "09-06", "11-25", "12-24"))
MONTHS = (19, 19, 22, 22, 20, 21, 21, 22, 21, 21, 21, 22)


def expected(d):
    if not START <= d < UNTIL or d.weekday() >= 5:
        return None
    label = d.isoformat()
    if d.year == 2027 and label[5:] in HOLIDAYS:
        return None
    # The Sunday changes cannot coincide with a regular equity close.
    summer = date(2027,3,14) <= d < date(2027,11,7)
    ny = timezone(timedelta(hours=-4 if summer else -5))
    early = label == "2027-11-26"
    local = datetime(d.year,d.month,d.day,13 if early else 16,tzinfo=ny)
    return dict(day=label, zone="America/New_York", session_kind="early" if early else "standard",
                end_local=local.isoformat(), end_utc=utc(local))


def utc(t):
    return t.astimezone(UTC).isoformat().replace("+00:00","Z")


def check(clock):
    """Assert each expected date, close, carry and boundary against the supplied namespace."""
    groups, by_month, hours = Counter(), Counter(), Counter()
    def compare(group, key, got, want):
        groups[group] += 1
        if type(got) is not type(want) or got != want:
            raise AssertionError((group, key, got, want))

    def recent(group, stamp, day):
        compare(group, stamp, clock["latest"]("US",stamp), day)

    previous = None
    for n in range((UNTIL-START).days):
        d = START + timedelta(days=n)
        key = d.isoformat()
        want = expected(d)
        result = clock["session"]("US",key)
        recent("midnight", key+"T00:00:00Z", previous)
        if want is None:
            compare("closed", key, result, None)
            recent("holiday_or_weekend", key+"T21:00:00Z", previous)
        else:
            actual = {k:result.get(k) for k in want} if type(result) is dict else result
            compare("session", key, actual, want)
            end = datetime.fromisoformat(want["end_utc"])
            recent("before", utc(end-TICK), previous)
            recent("at", utc(end), key)
            recent("after", utc(end+TICK), key)
            if d.year == 2027:
                by_month[d.month] += 1
                hours[str(end.hour)] += 1
            previous = key
        recent("end_of_day", key+"T23:59:59.999999Z", previous)
    if (tuple(by_month[m] for m in range(1,13)) != MONTHS or
        dict(hours) != {"18":1,"20":165,"21":85}):
        raise AssertionError("calendar reconciliation")

    # Independent literals also discriminate fixed-offset, federal-holiday and
    # overnight assumptions even if the date loop itself is modified.
    for stamp, day in (
        ("2026-12-31T20:59:59Z","2026-12-30"),
        ("2026-12-31T21:00:00Z","2026-12-31"),
        ("2027-01-01T21:00:00Z","2026-12-31"),
        ("2027-01-04T02:00:00Z","2026-12-31"),
        ("2027-01-04T14:30:00Z","2026-12-31"),
        ("2027-01-04T20:59:59.999999Z","2026-12-31"),
        ("2027-01-04T21:00:00Z","2027-01-04"),
        ("2027-03-14T06:59:59Z","2027-03-12"),
        ("2027-03-14T07:00:00Z","2027-03-12"),
        ("2027-03-15T20:00:00Z","2027-03-15"),
        ("2027-03-26T20:00:00Z","2027-03-25"),
        ("2027-06-18T20:00:00Z","2027-06-17"),
        ("2027-07-02T17:00:00Z","2027-07-01"),
        ("2027-07-05T20:00:00Z","2027-07-02"),
        ("2027-10-11T20:00:00Z","2027-10-11"),
        ("2027-11-07T05:59:59Z","2027-11-05"),
        ("2027-11-07T06:00:00Z","2027-11-05"),
        ("2027-11-08T20:00:00Z","2027-11-05"),
        ("2027-11-11T21:00:00Z","2027-11-11"),
        ("2027-11-26T17:59:59.999999Z","2027-11-24"),
        ("2027-11-26T18:00:00Z","2027-11-26"),
        ("2027-12-24T21:00:00Z","2027-12-23"),
        ("2027-12-31T21:00:00Z","2027-12-31")):
        recent("adverse", stamp, day)
    for stamp in ("2026-12-29T23:59:59.999999Z","2028-01-01T00:00:00Z","2028-01-01T03:59:59Z",
                  "2027-02-29T12:00:00Z","2027-01-04T21:00:00","2027-01-04T21:00:60Z",
                  "2027-01-04","2027-01-04X21:00:00Z",None):
        recent("invalid_or_outside", stamp, None)
    for key in ("2026-12-29","2028-01-03","2027-02-29","20270104","2027-01-04T21:00:00Z",None):
        compare("invalid_or_outside", key, clock["session"]("US",key), None)
    return dict(cases=sum(groups.values()), groups=dict(groups), days=(UNTIL-START).days,
                sessions_2027=sum(by_month.values()), end_hours_utc=dict(hours),
                bridge_sessions=groups["session"]-sum(by_month.values()))
