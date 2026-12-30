"""2027 Israel civil-calendar and year-turn tests. No network or stored daily series."""
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone, UTC

DAY = timedelta(days=1)
EPS = timedelta(microseconds=1)
FIRST = date(2026,12,30)
STOP = date(2028,1,1)


def _tishri(year):
    """Civil new year by the fixed Hebrew calendar, in Gregorian ordinals."""
    def boundary(y):
        m = (235*y-234)//19
        days = 29*m + (12084+13753*m)//25920
        return days+int(3*(days+1)%7<3)
    start = boundary(year)
    if boundary(year+1)-start==356:
        start += 2
    elif start-boundary(year-1)==382:
        start += 1
    return date.fromordinal(start-1373427)


def _civil():
    rh = _tishri(5788)
    av = rh-(29+30)*DAY
    sivan = av-(29+30)*DAY
    iyar = sivan-29*DAY
    nisan = iyar-30*DAY
    purim = nisan-16*DAY
    pesach = nisan+14*DAY
    sukkot = rh+14*DAY
    independence = iyar+4*DAY
    fast = av+8*DAY
    assert rh==date(2027,10,2) and pesach==date(2027,4,22)
    assert independence.isoweekday()==3 and fast.isoweekday()==4
    with_eve = {pesach,pesach+6*DAY,independence,sivan+5*DAY,
                rh,rh+9*DAY,sukkot,sukkot+7*DAY}
    off = with_eve | {f-DAY for f in with_eve} | {rh+DAY,purim,fast}
    return off,pesach,sukkot


def _changes():
    """IANA Zion rule in local pre-transition wall time."""
    spring,autumn = date(2027,3,23),date(2027,10,31)
    spring += ((4-spring.weekday())%7)*DAY
    autumn -= ((autumn.weekday()-6)%7)*DAY
    def utc(d,offset):
        return datetime.combine(d,time(2),timezone(timedelta(hours=offset))).astimezone(UTC)
    return utc(spring,2),utc(autumn,3)


def _iso(instant):
    return instant.isoformat().replace("+00:00","Z")


def _expected(d,civil,changes):
    off,pesach,sukkot = civil
    if d.isoweekday()>=6 or d in off:
        return None
    if d.weekday()==4:
        if d+2*DAY in off:
            return None
        mode,clock = "friday",time(13,50)
    elif pesach<d<pesach+5*DAY or sukkot<d<sukkot+6*DAY:
        mode,clock = "interim",time(14,30)
    else:
        mode,clock = "standard",time(17,30)
    summer = changes[0] <= datetime.combine(d,time(12),UTC) < changes[1]
    return mode,datetime.combine(d,clock,timezone(timedelta(hours=2+int(summer))))


def check(clock):
    if not __debug__:
        raise ValueError("Assertions required")
    session,latest = clock["session"],clock["latest"]
    civil,changes = _civil(),_changes()
    assert tuple(map(_iso,changes))==("2027-03-26T00:00:00Z","2027-10-30T23:00:00Z")
    previous = None
    counts = Counter()
    quarters = [0]*4
    shifts = Counter()
    total = 0
    for i in range((STOP-FIRST).days):
        d = FIRST+i*DAY
        key = d.isoformat()
        midnight = datetime.combine(d,time(),UTC)
        assert latest("IL",_iso(midnight))==previous,key
        expected = _expected(d,civil,changes)
        actual = session("IL",key)
        if "previous" in clock:
            assert clock["previous"]("IL",key)==(previous if expected else None),key
        if expected is None:
            assert actual is None,key
        else:
            mode,local = expected
            end = local.astimezone(UTC)
            assert actual and actual["day"]==key and actual["zone"]=="Asia/Jerusalem",key
            assert actual["session_kind"]==mode and actual["end_local"]==local.isoformat(),key
            assert actual["end_utc"]==_iso(end),key
            assert latest("IL",_iso(end-EPS))==previous,key
            assert latest("IL",_iso(end))==latest("IL",_iso(end+EPS))==key,key
            previous = key
            total += 1
            if d.year==2027:
                counts[mode] += 1
                quarters[(d.month-1)//3] += 1
                shifts["summer" if local.utcoffset()==timedelta(hours=3) else "winter"] += 1
        assert latest("IL",_iso(midnight+DAY-EPS))==previous,key
    # Explicit examples catch a foreign ETF exclusion, a reused Sunday rule,
    # intermediate holiday precedence or a civil date used as a UTC transition.
    for iso,utc in (("2026-12-31","15:30"),("2027-01-01","11:50"),
                    ("2027-01-04","15:30"),("2027-03-26","10:50"),
                    ("2027-04-23","10:50"),("2027-04-26","11:30"),
                    ("2027-10-29","10:50"),("2027-11-01","15:30"),
                    ("2027-12-31","11:50")):
        assert session("IL",iso)["end_utc"]==iso+"T"+utc+":00Z",iso
    for d in ("2026-12-29","2027-01-02","2027-01-03","2027-02-29","2027-10-08",
              "2028-01-01","2028-01-03"):
        assert session("IL",d) is None,d
    assert latest("IL","2027-01-03T10:00:00Z")=="2027-01-01"
    assert latest("IL","2026-12-29T23:59:59Z") is None
    assert latest("IL","2028-01-01T00:00:00Z") is None
    assert counts==dict(standard=193,friday=48,interim=5)
    assert shifts==dict(summer=142,winter=104)
    assert quarters==[63,57,65,61] and total==248
    return dict(checked_days=(STOP-FIRST).days,session_boundaries=total,bridge_sessions=2,
                year_sessions=sum(quarters),quarters=quarters,by_kind=dict(counts),
                by_clock=dict(shifts),dst_utc=list(map(_iso,changes)))
