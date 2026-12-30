"""2026 civil-time audit only. No market data, external imports or network calls."""
from calendar import monthrange
from datetime import UTC, date, datetime, time, timedelta, timezone
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DAY = timedelta(days=1)


def calculated():
    # Public-domain tzdb Asia/Jerusalem. Use each pre-transition offset.
    start = date(2026,3,23)
    start += timedelta(days=(4-start.weekday()) % 7)
    stop = date(2026,10,monthrange(2026,10)[1])
    stop -= timedelta(days=(stop.weekday()-6) % 7)
    def at_two(day,hours):
        return datetime.combine(day,time(2),timezone(timedelta(hours=hours))).astimezone(UTC)
    return at_two(start,2),at_two(stop,3)


def validate(data):
    if (data["timezone"]!="Asia/Jerusalem" or type(data["year"]) is not int or data["year"]!=2026
            or data["tzdb"]!="2026f" or data["scope"]!="Israel civil time only"):
        raise ValueError("scope")
    start,end = calculated()
    for key,t in (("summer_start_utc",start),("summer_end_exclusive_utc",end)):
        if data[key] != t.isoformat().replace("+00:00","Z"):
            raise ValueError("transition")
    winter,summer = data["standard_offset_seconds"],data["summer_offset_seconds"]
    if type(winter) is not int or type(summer) is not int or (winter,summer)!=(7200,10800):
        raise ValueError("offset")
    def local(t):
        delta = summer if start <= t < end else winter
        return t.astimezone(timezone(timedelta(seconds=delta)))
    one = timedelta(seconds=1)
    edges = [local(t).isoformat() for t in (start-one,start,end-one,end)]
    if edges != ["2026-03-27T01:59:59+02:00","2026-03-27T03:00:00+03:00",
                 "2026-10-25T01:59:59+03:00","2026-10-25T01:00:00+02:00"]:
        raise ValueError("civil boundary")
    return local


def verify():
    data = json.loads((HERE/"dates.json").read_text(encoding="utf-8"))
    local = validate(data)
    negative = [dict(year=2025),dict(summer_offset_seconds=True),
                dict(summer_start_utc="2026-03-27T02:00:00Z"),
                dict(summer_end_exclusive_utc="2026-10-25T00:00:00Z")]
    for change in negative:
        try:
            validate(data | change)
        except ValueError:
            continue
        raise ValueError("accepted altered civil time")
    days = [date(2026,1,1)+k*DAY for k in range(365)]
    weekdays = [sum(d.weekday()<5 and (d.month-1)//3==q for d in days) for q in range(4)]
    if weekdays!=[64,65,66,66] or [d.isoweekday() for d in
            (days[0]-DAY,*days[:5],days[8],days[-1])]!=[3,4,5,6,7,1,5,4]:
        raise ValueError("weekday arithmetic")
    for day in days:
        t = datetime.combine(day,time(12),UTC)
        expected = 15 if date(2026,3,27)<=day<date(2026,10,25) else 14
        if local(t).hour!=expected or local(t).astimezone(UTC)!=t:
            raise ValueError("offset mismatch")
    return dict(scope=data["scope"],days_checked=len(days),gregorian_weekdays=weekdays,
                dst_start=data["summer_start_utc"],dst_end=data["summer_end_exclusive_utc"],
                altered_inputs_rejected=len(negative))


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
