"""IL synthetic session controls, derived independently from Hebrew calendar arithmetic.

No exchange calendar files, network, prices, local clock or accounts.
"""
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone, UTC
from functools import lru_cache

DAY = timedelta(days=1)
STEP = timedelta(microseconds=1)
FIRST = date(2026,1,1)
STOP = date(2028,1,1)


def _new_year(y):
    def elapsed(year):
        m = (235*year-234)//19
        d = 29*m+(12084+13753*m)//25920
        return d+int((3*(d+1))%7<3)
    n = elapsed(y)
    delta = 2 if elapsed(y+1)-n==356 else 1 if n-elapsed(y-1)==382 else 0
    return date.fromordinal(n+delta-1373427)


@lru_cache(maxsize=2)
def _policy(y):
    assert y in (2026,2027)
    rh = _new_year(y+3761)
    av = rh-59*DAY
    sivan = av-59*DAY
    iyar = sivan-29*DAY
    nisan = iyar-30*DAY
    p,s = nisan+14*DAY,rh+14*DAY
    fast,independence = av+8*DAY,iyar+4*DAY
    assert fast.isoweekday()==4 and independence.isoweekday()==3
    festivals = {p,p+6*DAY,independence,sivan+5*DAY,rh,rh+9*DAY,s,s+7*DAY}
    off = festivals | {d-DAY for d in festivals} | {rh+DAY,nisan-16*DAY,fast}
    if y==2026:
        off.add(date(2026,10,27))
    # tzdb Zion rules, local dates. The transition precedes both auctions.
    spring,autumn = date(y,3,23),date(y,10,31)
    spring += ((4-spring.weekday())%7)*DAY
    autumn -= ((autumn.weekday()-6)%7)*DAY
    return off,p,s,spring,autumn


def _bounds(day):
    if not FIRST<=day<STOP or day.isoweekday()>5:
        return None
    off,p,s,spring,autumn = _policy(day.year)
    if day in off:
        return None
    if day.isoweekday()==5:
        if day<date(2026,1,5) or day+2*DAY in off:
            return None
        mode,end = "friday",time(13,50)
    elif p<day<p+5*DAY or s<day<s+6*DAY:
        mode,end = "interim",time(14,30)
    else:
        mode,end = "standard",time(17,30)
    zone = timezone(timedelta(hours=3 if spring<=day<autumn else 2))
    def utc(t):
        return datetime.combine(day,t,zone).astimezone(UTC)
    return utc(time(9,59)),utc(time(10,15)),utc(end),mode


def _iso(t):
    return t.isoformat().replace("+00:00","Z")


def check(session_window):
    if not __debug__:
        raise ValueError("Assertions required")
    counts = Counter()
    types = {2026:Counter(),2027:Counter()}
    basis = set()

    def refusal(observed,status):
        assert observed["status"]==status,observed
        assert all(observed[k] is None for k in ("day","start_utc","end_utc","session_kind","start_basis")),observed

    def inspect(t,want,stamp=None):
        text = stamp or _iso(t)
        response = session_window("IL",text)
        if want is None:
            refusal(response,"out_of_scope")
            counts["without_next"]+=1
            return
        opening,_,closing,kind = want
        assert opening>t
        assert response["status"]=="scheduled" and response["country"]=="IL",text
        assert response["day"]==opening.date().isoformat() and response["session_kind"]==kind,text
        assert (response["start_utc"],response["end_utc"])==(_iso(opening),_iso(closing)),text
        assert response["start_basis"]=="earliest_share_auction_bound"
        basis.add(response["start_basis"])
        counts["positive"]+=1

    # Walk backwards, carrying the next scheduled window independently of
    # Sunday's settlement, month or calendar year. No per-day export is built.
    following = None
    day = STOP-DAY
    while day>=FIRST:
        bounds = _bounds(day)
        midnight = datetime.combine(day,time(),UTC)
        inspect(midnight,bounds or following)
        inspect(midnight+DAY-STEP,following)
        if bounds:
            start,b,end,mode = bounds
            types[day.year][mode]+=1
            assert b-start==timedelta(minutes=16)
            inspect(start-STEP,bounds)
            for t in (start,start+STEP,b-STEP,b,b+STEP,end-STEP,end,end+STEP):
                inspect(t,following)
            following = bounds
        day -= DAY

    assert types[2026]==dict(standard=193,friday=46,interim=5)
    assert types[2027]==dict(standard=193,friday=48,interim=5)
    assert len(basis)==1
    examples = {
        "2026-01-01T07:59:00Z":"2026-01-05",
        "2026-03-26T07:59:00Z":"2026-03-27",
        "2026-04-03T06:59:00Z":"2026-04-06",
        "2026-09-18T08:00:00Z":"2026-09-22",
        "2026-10-27T05:00:00Z":"2026-10-28",
        "2026-12-31T07:59:00Z":"2027-01-01",
        "2026-12-31T23:59:59Z":"2027-01-01",
        "2027-01-01T07:59:00Z":"2027-01-04",
        "2027-01-03T06:00:00Z":"2027-01-04",
        "2027-04-23T06:59:00Z":"2027-04-26",
        "2027-10-08T05:00:00Z":"2027-10-12",
        "2027-10-29T06:59:00Z":"2027-11-01",
    }
    for text,target in examples.items():
        inspect(datetime.fromisoformat(text),_bounds(date.fromisoformat(target)))
    for n in range(1,7):
        text = "2027-01-01T07:58:59."+"9"*n+"Z"
        inspect(datetime.fromisoformat(text),_bounds(date(2027,1,1)),text)
    invalid_values = (True,None,datetime(2027,1,1),"2027-01-01","2027-02-29T07:00:00Z",
                      "2027-01-01T08:00:00.0000001Z","2027-01-01T08:00:00",
                      "2027-01-01T08:00:00+00:00","2027-01-01T08:00:00+02:00")
    for invalid in invalid_values:
        refusal(session_window("IL",invalid),"invalid_time")
    refusal(session_window("XX","2027-01-01T00:00:00Z"),"unsupported_market")
    refusal(session_window("IL","2025-12-31T23:59:59.999999Z"),"out_of_scope")
    refusal(session_window("IL","2028-01-01T00:00:00Z"),"out_of_scope")
    return dict(calendar_days=(STOP-FIRST).days,by_year={str(y):dict(t) for y,t in types.items()},
                starts=sum(sum(t.values()) for t in types.values()),start_basis=next(iter(basis)),
                decisions=dict(counts),explicit_dates=len(examples),negative_inputs=len(invalid_values)+3)
