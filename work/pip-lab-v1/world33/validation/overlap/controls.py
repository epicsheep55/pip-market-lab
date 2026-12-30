"""Independent 2026 IL controls. Calendar arithmetic and synthetic rows only.

Civil rules and provenance are discussed in Proof.md. No daily exchange table
is read, copied or exported. Test hours are the proposed regular-equity policy.
"""
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent
DAY = timedelta(days=1)
EPS = timedelta(microseconds=1)


def tishri(year):
    """Fixed Hebrew calendar, civil New Year in proleptic Gregorian ordinals."""
    def preliminary(y):
        months = (235*y-234)//19
        d = 29*months + (12084+13753*months)//25920
        return d+int((3*(d+1))%7<3)
    d = preliminary(year)
    correction = 2 if preliminary(year+1)-d==356 else 1 if d-preliminary(year-1)==382 else 0
    return date.fromordinal(d+correction-1373427)


def civil():
    # Count backward from Tishri across Elul, Av, Tammuz, Sivan, Iyar and Nisan.
    rh = tishri(5787)
    av = rh-59*DAY
    sivan = av-59*DAY
    iyar = sivan-29*DAY
    nisan = iyar-30*DAY
    adar = nisan-29*DAY
    dates = dict(purim=adar+13*DAY,passover=nisan+14*DAY,independence=iyar+4*DAY,
                 weeks=sivan+5*DAY,fast=av+8*DAY,new_year=rh,atonement=rh+9*DAY,
                 booths=rh+14*DAY,election=date(2026,10,27))
    # In this year neither Independence Day nor the fast moves for observance.
    assert dates["independence"].isoweekday()==3 and dates["fast"].isoweekday()==4
    return dates


def expected(d,h):
    """Independent weekday and holiday projections, restricted to 2026."""
    # The first Friday predates cutover. Sunday is excluded at the transition.
    if d.isoweekday()>5 or d<date(2026,1,5) and d.isoweekday()==5:
        return None
    p,b = h["passover"],h["booths"]
    if d in {h["purim"],h["fast"],h["election"]}:
        return None
    festivals = (p,p+6*DAY,h["independence"],h["weeks"],h["new_year"],
                 h["new_year"]+DAY,h["atonement"],b,b+7*DAY)
    if any((f-d).days in (0,1) for f in festivals):
        return None
    if d.isoweekday()==5:
        if any((f-d).days in (2,3) for f in festivals):
            return None
        return "friday",time(13,50)
    if 1<=(d-p).days<=4 or 1<=(d-b).days<=5:
        return "interim",time(14,30)
    return "standard",time(17,30)


def verify():
    if not __debug__:
        raise ValueError("Assertions required")
    engine = runpy.run_path(str(HERE.parent/"sessions.py"))
    session,latest,assess = (engine[k] for k in ("session","latest","assess"))
    cal = runpy.run_path(str(HERE/"verify.py"))
    local = cal["validate"](json.loads((HERE/"dates.json").read_text(encoding="utf-8")))
    h = civil()
    quarters = [0]*4
    kinds = dict(standard=0,friday=0,interim=0)
    previous = None
    first = None
    prior_end = None
    def row(day,**overrides):
        return dict(country="IL",venue="XTAE",kind="common",currency="ILS",price_kind="close",
                    price="1.00",asof=day) | overrides
    for n in range(365):
        d = date(2026,1,1)+n*DAY
        day = d.isoformat()
        observed = session("IL",day)
        test = expected(d,h)
        after = datetime.combine(d,time(19),UTC)
        if test is None:
            assert observed is None,day
            assert latest("IL",after)==previous,day
            refused = assess(row(day),after,retrieved_utc=after)
            assert refused["state"]=="non_session" and refused["close_eligible"] is False,day
            if previous:
                carry = assess(row(previous),after,retrieved_utc=prior_end+EPS)
                assert carry["state"]=="latest_close" and carry["lag_sessions"]==0,day
            continue
        mode,clock = test
        offset = local(datetime.combine(d,time(12),UTC)).utcoffset()
        close = datetime.combine(d,clock,timezone(offset)).astimezone(UTC)
        assert observed["session_kind"]==mode and observed["day"]==day,day
        assert observed["end_utc"]==close.isoformat().replace("+00:00","Z"),day
        assert observed["end_local"]==local(close).isoformat(),day
        assert latest("IL",close-EPS)==previous and latest("IL",close)==day,day
        assert latest("IL",after)==day and latest("IL",local(close))==day,day
        early = assess(row(day),after,retrieved_utc=close-EPS)
        edge = assess(row(day),after,retrieved_utc=close)
        timely = assess(row(day),after,retrieved_utc=close+EPS)
        assert early["state"]=="before_close" and not early["close_eligible"],day
        assert edge["state"]=="latest_close" and not edge["close_eligible"],day
        assert timely["state"]=="latest_close" and timely["close_eligible"],day
        assert timely["lag_sessions"]==0 and timely["latest"]==day,day
        assert not assess(row(day),after,retrieved_utc=after,feed_utc=close-EPS)["close_eligible"],day
        assert not assess(row(day),after)["close_eligible"],day
        assert not assess(row(day,kind="fund"),after,retrieved_utc=after)["close_eligible"],day
        if previous:
            old = assess(row(previous),after,retrieved_utc=prior_end+EPS)
            assert old["lag_sessions"]==1 and old["state"]=="stale_close",day
            linked = assess(row(day,prior="0.99",prior_asof=previous),after,retrieved_utc=after)
            assert linked["prior_state"]=="adjacent_date",day
        else:
            first = day
            boundary = assess(row(day,prior="0.99",prior_asof="2025-12-31"),after,retrieved_utc=after)
            assert boundary["prior_state"]=="unverified"
        previous,prior_end = day,close
        quarters[(d.month-1)//3] += 1
        kinds[mode] += 1
    assert first=="2026-01-01" and previous=="2026-12-31"
    assert quarters==[62,57,61,64] and sum(kinds.values())==244
    # Settlement alone cannot promote an old close or veto an ordinary share.
    for d,active in ((h["purim"]+DAY,True),(h["passover"]-DAY,False),
                     (h["atonement"]-3*DAY,False),(h["election"],False)):
        at = datetime.combine(d,time(19),UTC)
        assert assess(row(d.isoformat()),at,retrieved_utc=at)["close_eligible"] is active
    assert latest("IL","2026-01-04T22:00:00Z")==first
    assert latest("IL","2026-12-31T23:59:59Z")==previous
    assert latest("IL","2027-01-01T00:00:00Z") is None
    return dict(days_checked=365,quarters=quarters,by_kind=kinds,closed=365-sum(quarters),
                eligible_boundaries=sum(quarters),prior_links_checked=sum(quarters)-1,
                settlement_controls=4,year_boundary_prior="unverified")


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
