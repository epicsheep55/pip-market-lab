"""Predeclared fictional TWSE receipt challenges. No file reads or transport.

Only 2026-12-31 [08:00,08:30) and [15:36,15:52) UTC are in scope.
Both client stamps must fit. A valid date comes from the CSV. If supplied,
the server clock for a target-day receipt must be at least 06:30 UTC.
"""
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from hashlib import sha256


DAY = datetime(2026,12,31,tzinfo=UTC)
US = timedelta(microseconds=1)
SPAN = timedelta(seconds=2)
CLOSE = DAY.replace(hour=6,minute=30)
SLOTS = {
    "early": (DAY.replace(hour=8),DAY.replace(hour=8,minute=30)),
    "late": (DAY.replace(hour=15,minute=36),DAY.replace(hour=15,minute=52)),
}
TARGET = "target_day"
BEFORE = "prior_day_only"
HOLD = "withheld"
HEADER = "日期,證券代號,證券名稱,成交股數,成交金額,開盤價,最高價,最低價,收盤價,漲跌價差,成交筆數"


def fake_csv(day="1151231", *, other=None, blank=False):
    """One supported synthetic stock, one missing close, one unknown unit."""
    mark = "" if blank else "7.125"
    return ("\r\n".join([
        HEADER,
        f"{day},7001,Fictional A,8,57,7,8,6,{mark},0,2",
        f"{other or day},7002,Fictional B,9,90,10,11,9,,0,1",
        f"{day},00123K,Fictional C,3,9,3,4,2,3,0,1",
        "",
    ])).encode("utf-8")


def utc(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def ticket(raw,start,end):
    return dict(
        bytes=len(raw),bytes_limit=2_000_000,content_encoding="identity",
        content_length=len(raw),elapsed_ms=(end-start)//timedelta(milliseconds=1),
        error=None,http_status=200,last_modified_utc=None,mime="text/csv",redirects=0,
        requested_utc=utc(start),retrieved_utc=utc(end),server_utc=utc(start.replace(microsecond=0)),
        sha256=sha256(raw).hexdigest(),source_age_s=None,
        source_url="https://www.twse.com.tw/exchangeReport/STOCK_DAY_ALL?response=open_data",
        status="captured",
    )


def fixtures():
    target = fake_csv()
    before = fake_csv("1151230")
    for slot,(lo,hi) in SLOTS.items():
        for delta,label in ((-US,"before"),(timedelta(),"exact"),(US,"after")):
            start,end = lo+delta,hi+delta
            yield slot,"start "+label,ticket(target,start,start+SPAN),target,TARGET if delta>=timedelta() else HOLD
            yield slot,"end "+label,ticket(target,end-SPAN,end),target,TARGET if delta<timedelta() else HOLD
        later = lo+timedelta(minutes=2)
        def receipt(raw):
            return ticket(raw,later,later+SPAN)
        req = receipt(target)
        yield slot,"prior",receipt(before),before,BEFORE
        yield slot,"prior absent server",receipt(before)|dict(server_utc=None),before,BEFORE
        yield slot,"prior preclose",receipt(before)|dict(server_utc=utc(CLOSE-US)),before,BEFORE
        yield slot,"target absent server",req|dict(server_utc=None),target,TARGET
        for label,t,expected in (("preclose",CLOSE-US,HOLD),("close",CLOSE,TARGET),
                                 ("postclose",CLOSE+US,TARGET)):
            yield slot,label,req|dict(server_utc=utc(t)),target,expected
        for label,raw in [
            ("mixed newer first",fake_csv(other="1151230")),
            ("mixed older first",fake_csv("1151230",other="1151231")),
            ("two days back",fake_csv("1151229")),("future",fake_csv("1160101")),
            ("no supported mark",fake_csv(blank=True)),("empty",b""),
            ("schema only",(HEADER+"\n").encode("utf-8")),
        ]:
            yield slot,label,receipt(raw),raw,HOLD
        other_slot = "early" if slot=="late" else "late"
        yield other_slot,"wrong slot",req,target,HOLD
        yield slot,"digest for other day",receipt(before),target,HOLD
        for key in req:
            reduced = {k:v for k,v in req.items() if k!=key}
            yield slot,"absent "+key,reduced,target,HOLD
        for status in (204,301,304,403,429,503):
            yield slot,"HTTP "+str(status),req|dict(http_status=status),target,HOLD
        for code in (403,429):
            denied = receipt(b"")|dict(http_status=code,status="denied",error="refused")
            yield slot,"denial "+str(code),denied,b"",HOLD
        for label,changes in [
            ("reversed",dict(retrieved_utc=utc(later-US),elapsed_ms=0)),
            ("elapsed conflict",dict(elapsed_ms=20000)),
            ("missing zone",dict(requested_utc=utc(later)[:-1])),
            ("bad date",dict(retrieved_utc="2026-12-32T08:00:02.000000Z")),
            ("server ahead",dict(server_utc=utc(later+SPAN+timedelta(seconds=61)))),
            ("server invalid",dict(server_utc="")),
            ("failed status",dict(status="unavailable")),
            ("denied",dict(status="denied")),("reported error",dict(error="failed")),
            ("wrong mime",dict(mime="text/html")),("redirect",dict(redirects=1)),
            ("count mismatch",dict(bytes=len(target)+1)),
            ("header mismatch",dict(content_length=len(target)-1)),
            ("negative age",dict(source_age_s=-1)),
        ]:
            yield slot,label,req|changes,target,HOLD
        yield slot,"too slow",ticket(target,later,later+timedelta(seconds=27)),target,HOLD
    for slot in ("EARLY","late ",""):
        start = SLOTS["early"][0]
        yield slot,"unknown slot",ticket(target,start,start+SPAN),target,HOLD


def supplemental():
    target = fake_csv()
    prior_unpriced = fake_csv("1151230",blank=True)
    for slot,(lo,_) in SLOTS.items():
        end = lo+timedelta(seconds=3)
        req = ticket(target,lo,end)
        yield slot,"extra key",req|dict(verified=True),target,HOLD
        yield slot,"prior entirely unpriced",ticket(prior_unpriced,lo,end),prior_unpriced,HOLD
        for delta in (-2001,-2000,2000,2001):
            change = req|dict(elapsed_ms=3000+delta)
            expected = TARGET if abs(delta)<=2000 else HOLD
            yield slot,"elapsed delta "+str(delta),change,target,expected


def check_receipt(assessment):
    counts = Counter()
    for slot,label,request,raw,expected in (*fixtures(),*supplemental()):
        case = f"{slot} {label}"
        copied = deepcopy(request)
        answer = assessment(slot,copied,raw)
        if copied!=request:
            raise ValueError(case+" mutated input")
        if answer["status"]!=expected or type(answer["replayed"]) is not bool:
            raise ValueError(f"{case} expected {expected}, got {answer['status']}")
        if expected==HOLD:
            if (answer["replayed"] or answer["asof"] is not None or
                    any(type(answer[k]) is not int or answer[k]!=0 for k in ("rows","supported_closes"))):
                raise ValueError(case+" leaked eligibility evidence")
        else:
            day = "2026-12-31" if expected==TARGET else "2026-12-30"
            wanted = dict(slot=slot,asof=day,rows=3,supported_closes=1,http_status=200,
                          requested_utc=request["requested_utc"],retrieved_utc=request["retrieved_utc"],
                          replayed=True)
            for key,value in wanted.items():
                if type(answer[key]) is not type(value) or answer[key]!=value:
                    raise ValueError(case+" incorrect "+key)
        counts[expected]+=1
    return dict(synthetic_cases=sum(counts.values()),**counts,research_only=True,orders=0)
