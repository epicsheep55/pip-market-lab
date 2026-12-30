"""Measure one confirmed, ordered equity path, without inserting observations."""
from datetime import datetime
from decimal import Decimal, localcontext


def _instant(value):
    if type(value) is not str:
        raise ValueError("Expected a UTC whole hour")
    instant = datetime.fromisoformat(value)
    if instant.strftime("%Y-%m-%dT%H:00Z") != value:
        raise ValueError("Expected a UTC whole hour")
    return instant


def _hours(start, finish):
    elapsed = finish - start
    return elapsed.days * 24 + elapsed.seconds // 3600


def measure(events, end):
    """Largest dollar episode. Equal peaks move forward, equal drops do not."""
    finish = _instant(end)
    if not events or events[0]["kind"] != "start":
        raise ValueError("Missing initial equity")
    times, values = [], []
    for index, event in enumerate(events):
        at = _instant(event["at"])
        value = event["equity"]
        if type(value) is not Decimal or not value.is_finite() or value < 0:
            raise ValueError("Expected finite nonnegative equity")
        if index == 0 and not value:
            raise ValueError("Expected positive initial equity")
        if index > 0 and event["kind"] not in ("mark", "sale"):
            raise ValueError("Unknown or duplicate opening event")
        if at > finish or (times and at < times[-1]):
            raise ValueError("Observation outside chronological path")
        if times and at == times[-1] and events[index-1]["kind"] == "sale" and event["kind"] == "mark":
            raise ValueError("A preceding close must come before the opening sale")
        times.append(at)
        values.append(value)

    # Compare differences exactly even when display precision is smaller.
    high = peak = trough = 0
    drop = Decimal(0)
    with localcontext() as ctx:
        ctx.prec = max(ctx.prec, max(x.adjusted() for x in values)
                       - min(x.as_tuple().exponent for x in values) + 2)
        for i, value in enumerate(values):
            if value >= values[high]:
                high = i
            elif values[high] - value > drop:
                drop = values[high] - value
                peak, trough = high, i
        numerator = drop * 100

    # Search by position, not strictly later timestamp. A same-instant sale
    # can recover a trough first observed at the preceding close.
    recovered = 0 if not drop else next(
        (i for i in range(trough + 1, len(values)) if values[i] >= values[peak]), None)
    until = finish if recovered is None else times[recovered]
    return dict(drop=drop, pct=numerator / values[peak],
                peak=events[peak], trough=events[trough],
                fall_hours=_hours(times[peak], times[trough]),
                recovery=None if recovered is None else events[recovered]["at"],
                underwater_hours=_hours(times[peak], until), censored=recovered is None)


def tests():
    """Synthetic paths, including timed boundaries and idle recovery intervals."""
    from datetime import timedelta

    def stamp(offset):
        return (datetime(2025, 1, 1) + timedelta(hours=offset)).strftime("%Y-%m-%dT%H:00Z")

    def path(rows):
        return [dict(kind=kind, at=stamp(at), hour=stamp(at - (kind == "mark")),
                     equity=Decimal(value), base=Decimal(8), symbol="", decision="")
                for kind, at, value in (("start", 0, "8"), *rows)]

    # Rows, end, peak index, trough index, drop, percent, fall, recovery hour,
    # elapsed underwater hours. The initial event always occupies index zero.
    cases = (
        ((), 120, 0, 0, "0", "0", 0, 0, 0),
        ((("sale", 25, "8.50"), ("sale", 71, "9")), 100,
         0, 0, "0", "0", 0, 0, 0),
        ((("mark", 1, "10"), ("mark", 2, "10"), ("mark", 3, "9"),
          ("mark", 4, "9"), ("sale", 5, "10")), 60,
         2, 3, "1", "10", 1, 5, 3),
        ((("mark", 3, "7"), ("sale", 3, "8")), 40,
         0, 1, "1", "12.5", 3, 3, 3),
        ((("mark", 4, "10"), ("sale", 4, "8.5")), 120,
         1, 2, "1.5", "15", 0, None, 116),
        ((("sale", 3, "7.50"), ("sale", 30, "7.75"), ("mark", 80, "8.01"),
          ("sale", 81, "7.9")), 120,
         0, 1, ".50", "6.25", 3, 80, 80),
        ((("mark", 1, "7"), ("sale", 2, "10"), ("mark", 3, "9"),
          ("sale", 6, "10")), 100,
         0, 1, "1", "12.5", 1, 2, 2),
        # An earlier 12.5% loss exceeds the later 10% in percentage terms,
        # but the larger dollar fall at the later peak is the requested one.
        ((("sale", 1, "7"), ("mark", 26, "20"), ("sale", 27, "18")), 75,
         2, 3, "2", "10", 1, None, 49),
        ((("sale", 6, "8"), ("mark", 35, "6"), ("sale", 36, "7.99")), 97,
         1, 2, "2", "25", 29, None, 91),
        ((("mark", 7, "7.99999999"), ("sale", 8, "8")), 48,
         0, 1, ".00000001", ".000000125", 7, 8, 8),
    )
    for rows, end, p, t, drop, pct, hours, recovery, elapsed in cases:
        events = path(rows)
        actual = measure(events, stamp(end))
        expected = dict(drop=Decimal(drop), pct=Decimal(pct), peak=events[p], trough=events[t],
                        fall_hours=hours, recovery=None if recovery is None else stamp(recovery),
                        underwater_hours=elapsed, censored=recovery is None)
        if actual != expected:
            raise AssertionError((actual, expected))

    invalid = ([], path((("sale", 2, "7"), ("mark", 2, "8"))),
               path((("mark", 4, "7"), ("sale", 3, "8"))),
               path((("mark", 11, "7"),)), path((("mark", 3, "NaN"),)))
    for events in invalid:
        try:
            measure(events, stamp(10))
        except ValueError:
            continue
        raise AssertionError("Invalid chronology or missing equity accepted")
    return len(cases) + len(invalid)
