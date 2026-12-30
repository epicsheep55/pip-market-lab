"""Offline 2026 synthetic clocks. No feed parsing, network or local time lookup."""
from datetime import date, datetime, timedelta
import json
import re

EAST = "America/New_York"


def native(day):
    """Local test contract uses MM/DD/YYYY. Preserve its native calendar date."""
    if type(day) is not str or not re.fullmatch(r"[0-9]{2}/[0-9]{2}/2026", day):
        raise ValueError("date")
    return date(2026, int(day[:2]), int(day[3:5]))


def local(day, clock, zone, *, initial=False):
    """Return a UTC comparison value only under explicit 2026 US Eastern assumptions."""
    if type(zone) is not str or zone != EAST:
        raise ValueError("zone")
    suffix = r"(?:\.[0-9]{3})?" if initial else ""
    if type(clock) is not str or not re.fullmatch(r"[0-9]{2}:[0-9]{2}:[0-9]{2}" + suffix, clock):
        raise ValueError("clock")
    x = datetime.fromisoformat(native(day).isoformat() + "T" + clock)
    if datetime(2026, 3, 8, 2) <= x < datetime(2026, 3, 8, 3):
        raise ValueError("nonexistent")
    if datetime(2026, 11, 1, 1) <= x < datetime(2026, 11, 1, 2):
        raise ValueError("ambiguous")
    summer = datetime(2026, 3, 8, 3) <= x < datetime(2026, 11, 1, 1)
    return x + timedelta(hours=4 if summer else 5)


def utc(value):
    if type(value) is not str or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value
    ):
        raise ValueError("utc")
    return datetime.fromisoformat(value[:-1])


def project(*, halt_date, halt_time, seen_utc, decision_utc, zone=None,
            resumption_date=None, quote_time=None, trade_time=None):
    """Test evidence chronology only. Raise ValueError when order is inadmissible."""
    halt = local(halt_date, halt_time, zone, initial=True)
    seen, decision = utc(seen_utc), utc(decision_utc)
    if halt > seen:
        raise ValueError("future_halt")
    if seen > decision:
        raise ValueError("not_seen")
    if resumption_date is None and (quote_time is not None or trade_time is not None):
        raise ValueError("orphan_time")
    if resumption_date is not None and native(resumption_date) < native(halt_date):
        raise ValueError("earlier_date")
    quote = local(resumption_date, quote_time, zone) if quote_time is not None else None
    trade = local(resumption_date, trade_time, zone) if trade_time is not None else None
    if any(t is not None and t < halt for t in (quote, trade)):
        raise ValueError("before_halt")
    if quote is not None and trade is not None and quote > trade:
        raise ValueError("reversed")

    def planned(t):
        return None if t is None else "future" if t > decision else "due_or_past"

    return dict(halt_native=native(halt_date).isoformat(),
                halt_utc=halt.isoformat() + "Z", quoted_schedule=planned(quote),
                trade_schedule=planned(trade), actual_quote=None, actual_trade=None,
                published_date=None, published_utc=None, current_status=None)


def check():
    fixture = dict(halt_date="12/29/2026", halt_time="19:30:00.001", zone=EAST,
                   seen_utc="2026-12-30T00:30:01Z", decision_utc="2026-12-30T14:25:00Z",
                   resumption_date="12/30/2026", quote_time="09:25:00", trade_time="09:30:00")
    good = [
        ({}, "due_or_past", "future"),
        (dict(decision_utc="2026-12-30T14:24:59Z"), "future", "future"),
        (dict(decision_utc="2026-12-30T14:30:00Z"), "due_or_past", "due_or_past"),
        (dict(decision_utc="2026-12-31T14:30:00Z"), "due_or_past", "due_or_past"),
        (dict(quote_time="09:30:00"), "future", "future"),
        (dict(quote_time=None), None, "future"),
        (dict(trade_time=None), "due_or_past", None),
        (dict(quote_time=None, trade_time=None), None, None),
        (dict(quote_time=None, trade_time=None, resumption_date=None), None, None),
        (dict(halt_time="19:30:01", decision_utc=fixture["seen_utc"]), "future", "future"),
    ]
    for change, q, t in good:
        row = project(**(fixture | change))
        assert (row["quoted_schedule"], row["trade_schedule"]) == (q, t)
        assert row["halt_native"] == "2026-12-29"
        assert all(row[k] is None for k in ("published_date", "published_utc",
                                            "actual_quote", "actual_trade", "current_status"))
    assert project(**fixture)["halt_utc"] == "2026-12-30T00:30:00.001000Z"
    bad = [
        (dict(halt_date="02/29/2026"), None),
        (dict(halt_date="10/12/2025"), "date"),
        (dict(halt_date="1/02/2026"), "date"),
        (dict(halt_time="24:00:00"), None),
        (dict(halt_time="19:30:00.0001"), "clock"),
        (dict(halt_time="19:30:00Z"), "clock"),
        (dict(halt_time=None), "clock"),
        (dict(zone=None), "zone"),
        (dict(zone="EST"), "zone"),
        (dict(quote_time=True), "clock"),
        (dict(quote_time="09:25:00.500"), "clock"),
        (dict(trade_time="09:25"), "clock"),
        (dict(trade_time=""), "clock"),
        (dict(resumption_date=None), "orphan_time"),
        (dict(resumption_date="12/28/2026"), "earlier_date"),
        (dict(resumption_date="12/29/2026", quote_time="19:30:00", trade_time=None), "before_halt"),
        (dict(resumption_date="12/29/2026", quote_time=None, trade_time="19:30:00"), "before_halt"),
        (dict(trade_time="09:24:59"), "reversed"),
        (dict(seen_utc="2026-12-30T00:30:00Z"), "future_halt"),
        (dict(decision_utc="2026-12-30T00:30:00Z"), "not_seen"),
        (dict(seen_utc="2026-12-30T00:30:01-05:00"), "utc"),
        (dict(decision_utc=None), "utc"),
        (dict(halt_date="03/08/2026", halt_time="02:00:00"), "nonexistent"),
        (dict(halt_date="03/08/2026", halt_time="02:59:59.999"), "nonexistent"),
        (dict(halt_date="11/01/2026", halt_time="01:00:00"), "ambiguous"),
        (dict(halt_date="11/01/2026", halt_time="01:59:59.999"), "ambiguous"),
        (dict(halt_date="03/07/2026", resumption_date="03/08/2026",
              quote_time="02:30:00"), "nonexistent"),
        (dict(halt_date="10/31/2026", resumption_date="11/01/2026", quote_time=None,
              trade_time="01:30:00"), "ambiguous"),
    ]
    for change, code in bad:
        try:
            project(**(fixture | change))
        except ValueError as err:
            assert code is None or str(err) == code, (code, str(err))
        else:
            raise AssertionError(change)
    edges = [
        ("03/08/2026", "01:59:59", "06:59:59"),
        ("03/08/2026", "03:00:00", "07:00:00"),
        ("11/01/2026", "00:59:59", "04:59:59"),
        ("11/01/2026", "02:00:00", "07:00:00"),
    ]
    for day, clock, expected in edges:
        assert local(day, clock, EAST).time().isoformat() == expected
    return dict(synthetic=len(good) + len(bad) + len(edges), admissible=len(good),
                rejected=len(bad), dst_boundary_controls=len(edges),
                actual_resumptions_inferred=0, publications_inferred=0, observed_records=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
