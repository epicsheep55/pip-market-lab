"""Purely offline checks of the first regular US open strictly after observation."""
from bisect import bisect_right
from collections import Counter
from datetime import UTC, date, datetime, timedelta, timezone

TICK = timedelta(microseconds=1)
DATES = {
    2026: {"01-01","01-19","02-16","04-03","05-25","06-19","07-03","09-07","11-26","12-25"},
    2027: {"01-01","01-18","02-15","03-26","05-31","06-18","07-05","09-06","11-25","12-24"},
}
SHORT = {"2026-11-27","2026-12-24","2027-11-26"}
SUMMER = {2026:("03-08","11-01"), 2027:("03-14","11-07")}


def z(t):
    return t.astimezone(UTC).isoformat().replace("+00:00","Z")


def reference():
    """Date first, then convert New York boundary times and index the actual instants."""
    opens = []
    for year in (2026,2027):
        first, last = SUMMER[year]
        for i in range(365):
            d = date(year,1,1) + timedelta(days=i)
            day = d.isoformat()
            if d.weekday() >= 5 or day[5:] in DATES[year]:
                continue
            offset = -4 if first <= day[5:] < last else -5
            start = datetime(year,d.month,d.day,9,30,tzinfo=timezone(timedelta(hours=offset)))
            end = start.replace(hour=13 if day in SHORT else 16,minute=0)
            opens.append((start.astimezone(UTC),end.astimezone(UTC),day))
    if Counter(t.year for t,_,_ in opens) != {2026:251,2027:251}:
        raise AssertionError("calendar size")
    if Counter(t.hour for _,t,_ in opens) != {18:3,20:330,21:169}:
        raise AssertionError("calendar hours")
    return opens


def check(session_window):
    sessions = reference()
    starts = [s for s,_,_ in sessions]
    tests, outcomes = Counter(), Counter()
    def test(group,stamp,market="US",status=None,day_check=None):
        if status is None:
            t = datetime.fromisoformat(stamp)
            i = bisect_right(starts,t)
            status = "scheduled" if i < len(starts) else "out_of_scope"
        reply = session_window(market,stamp)
        tests[group] += 1
        outcomes[status] += 1
        if not isinstance(reply,dict) or reply.get("status") != status:
            raise AssertionError((group,repr(stamp),status,reply))
        if status != "scheduled":
            for k in ("day","start_utc","end_utc","session_kind","start_basis"):
                if k not in reply or reply[k] is not None:
                    raise AssertionError((group,repr(stamp),"residual",k))
            return
        begin, end, day = sessions[i]
        if day_check is not None and day != day_check:
            raise AssertionError(("independent witness",stamp,day,day_check))
        want = dict(country="US",day=day,start_utc=z(begin),end_utc=z(end),start_basis="regular_core_open",
                    session_kind="early" if day in SHORT else "standard")
        if any(reply.get(k)!=v for k,v in want.items()):
            raise AssertionError((group,stamp,want,reply))
        if not (t < datetime.fromisoformat(reply["start_utc"]) < datetime.fromisoformat(reply["end_utc"])):
            raise AssertionError(("future session",stamp,reply))
        if i and t < starts[i-1]:
            raise AssertionError(("skipped opener",stamp,reply))

    for start,end,day in sessions:
        for group, instant in (("open",start),("close",end)):
            for dt in (-TICK,timedelta(0),TICK):
                test(group,z(instant+dt))
        test("during",z(start+(end-start)/2))
    for i in range(730):
        d=date(2026,1,1)+timedelta(days=i)
        test("midnight",d.isoformat()+"T00:00:00Z")
        test("day_end",d.isoformat()+"T23:59:59.999999Z")

    # Literal witnesses guard against treating a shutdown, overnight opening,
    # fixed UTC offset or the decision date alone as an eligible session.
    for stamp, day in (
        ("2026-01-01T00:00:00Z","2026-01-02"),
        ("2026-03-06T14:30:00Z","2026-03-09"),
        ("2026-03-09T13:29:59.999999Z","2026-03-09"),
        ("2026-03-09T13:30:00.0Z","2026-03-10"),
        ("2026-04-02T13:30:00.01Z","2026-04-06"),
        ("2026-07-02T13:30:00.001Z","2026-07-06"),
        ("2026-10-11T23:50:00.0001Z","2026-10-12"),
        ("2026-11-02T13:30:00.00001Z","2026-11-02"),
        ("2026-11-26T23:59:59Z","2026-11-27"),
        ("2026-11-27T14:30:00Z","2026-11-30"),
        ("2026-12-24T14:29:59.999999Z","2026-12-24"),
        ("2026-12-24T14:30:00.000000Z","2026-12-28"),
        ("2026-12-31T14:30:00Z","2027-01-04"),
        ("2027-01-04T02:00:00Z","2027-01-04"),
        ("2027-01-04T14:30:00Z","2027-01-05"),
        ("2027-03-14T07:00:00Z","2027-03-15"),
        ("2027-03-26T13:29:59Z","2027-03-29"),
        ("2027-06-17T13:30:00Z","2027-06-21"),
        ("2027-07-02T13:29:59.999999Z","2027-07-02"),
        ("2027-07-02T13:30:00Z","2027-07-06"),
        ("2027-11-07T06:00:00Z","2027-11-08"),
        ("2027-11-11T13:30:00Z","2027-11-11"),
        ("2027-11-26T14:30:00Z","2027-11-29"),
        ("2027-12-23T14:30:00Z","2027-12-27"),
        ("2027-12-31T14:29:59.999999Z","2027-12-31")):
        test("witness",stamp,day_check=day)
    for stamp in ("2025-12-31T23:59:59.999999Z","2027-12-31T14:30:00Z",
                  "2027-12-31T14:30:00.000001Z","2028-01-01T00:00:00Z"):
        test("scope",stamp,status="out_of_scope")
    for market in ("JP","XNAS","us","US ","U\u017f","",None,False,[],{}):
        test("unsupported","2026-12-30T15:00:00Z",market,status="unsupported_market")
    for stamp in (None,True,5,{},[],datetime(2026,1,2,tzinfo=UTC),b"2026-01-02T14:29:59Z","","2026-01-02","2026-01-02T14:29:59",
                  "2026-01-02T14:29:59+00:00","2026-01-02 14:29:59Z","2026-01-02T14:29:59z",
                  "2026-01-02T14:29:59.Z","2026-01-02T14:29:59.9999999Z","2026-01-02T14:30:00.0000001Z",
                  "2026-02-29T14:30:00Z","2027-02-29T14:30:00Z","2026-12-31T23:59:60Z",
                  "2026-12-31T24:00:00Z","2026-01-02T14:29:59Z\n","2026-01-02T14:29:59Z\x00",
                  "2026-01-02T14:29:5\u0669Z"):
        test("malformed",stamp,status="invalid_time")
    return dict(cases=sum(tests.values()),groups=dict(tests),outcomes=dict(outcomes),
                scheduled_days=len(sessions),shortened_days=len(SHORT))
