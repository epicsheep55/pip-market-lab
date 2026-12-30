"""Exercise an injected pure predicate only. No clock reads, files, schedules or collection.

Freeze exact UTC boundaries, strict Boolean use and historical receipt eligibility.
Any refused, unverified, malformed or same-day early report must block the late slot.
"""
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime, timedelta

EARLY = "2026-12-31T08:00:02Z"
LATE = "2026-12-31T15:36:01Z"
SUMMARY = dict(slot="early",status="prior_day_only",asof="2026-12-30",http_status=200,
               rows=1406,supported_closes=1368,requested_utc=EARLY,
               retrieved_utc="2026-12-31T08:00:03Z",replayed=True)


def _z(value):
    return value.isoformat().replace("+00:00","Z")


def _cases():
    micro = timedelta(microseconds=1)
    for name, stamp, summary, h, m, duration in (
        ("early",EARLY,None,8,0,30), ("late",LATE,SUMMARY,15,36,16)
    ):
        start = datetime(2026,12,31,h,m,tzinfo=UTC)
        stop = start + timedelta(minutes=duration)
        for point in (start,stop):
            for delta in (-micro,timedelta(0),micro):
                instant = point + delta
                yield "bound",name,_z(instant),False,summary,start <= instant < stop
        for digits in range(1,7):
            yield "precision",name,stamp[:-1]+"."+"1"*digits+"Z",False,summary,True
        for value in (True,0,1,0.0,None,"False",[],{}):
            yield "used",name,stamp,value,summary,False
        for value in (None,[],{},0,False,name.upper(),name+" "," "+name,name+"\n",""):
            yield "slot",value,stamp,False,summary,False
        for value in (None,0,True,[],{},start,stamp.encode(),stamp[:10],
                      stamp[:-1],stamp[:-1]+"z",stamp[:-1]+"+00:00",
                      stamp[:-1]+".Z",stamp[:-1]+".0000001Z",stamp[:-1]+",001Z",
                      stamp.replace("T"," "),stamp.replace("T","X"),stamp+"\n",stamp+"\x00",
                      stamp.replace("2026","2027"),stamp.replace("12-31","12-30"),
                      stamp.replace("12-31","11-31"),stamp.replace("2026","202\u0666"),
                      stamp[:17]+"60Z",stamp[:14]+"60:00Z"):
            yield "clock",name,value,False,summary,False
        # One case per UTC minute throughout this single calendar day.
        for minute in range(1440):
            at = datetime(2026,12,31,tzinfo=UTC) + timedelta(minutes=minute)
            yield "minute",name,_z(at),False,summary,start <= at < stop

    for early in (False,0,[],{},SUMMARY,dict(SUMMARY,status="denied")):
        yield "early_requires_none","early",EARLY,False,early,False
    for result in (None,False,True,{},[],tuple(SUMMARY.items()),"prior_day_only"):
        yield "late_requires_summary","late",LATE,False,result,False
    for key in SUMMARY:
        yield "missing","late",LATE,False,{k:v for k,v in SUMMARY.items() if k!=key},False
    for overrides,good in (({},True),({"http_status":403},False),({"http_status":429},False),
                           ({"status":"denied"},False),({"replayed":False},False),
                           ({"asof":"2026-12-31"},False),({"rows":0,"supported_closes":0},False)):
        evidence = dict(SUMMARY,allow_late=True,permission=True,verified=True,manual=True,
                        approval_count=100,success=True,**overrides)
        yield "untrusted_extras","late",LATE,False,evidence,good
    for key, values in (
        ("slot",["late","EARLY",None,False,[]]),
        ("status",["ok","prior_day_only ","denied","unavailable","same_day","new_session",None,True]),
        ("asof",["2026-12-31","2026-12-29","2027-01-01","1151230","2026-12-30T00:00:00Z",None,False]),
        ("http_status",[100,204,206,301,302,304,401,403,404,407,429,451,503,200.0,"200",True,None]),
        ("replayed",[False,1,1.0,"true",None,[],{}]),
        ("rows",[0,-1,1367,1406.0,"1406",True,False,None,[],{}]),
        ("supported_closes",[0,-1,1407,1368.0,"1368",True,False,None,[],{}]),
    ):
        for value in values:
            yield "report_"+key,"late",LATE,False,dict(SUMMARY,**{key:value}),False
    for total, supported, good in (
        (1,1,True), (2,1,True), (987,987,True), (1407,1368,True), (1,2,False),
        (True,1,False), (True,True,False), (1,True,False), (1.,1,False), (1,1.,False)
    ):
        yield "count_relation","late",LATE,False,dict(SUMMARY,rows=total,supported_closes=supported),good
    for field in ("requested_utc","retrieved_utc"):
        for value in (None,True,[],EARLY[:-1],EARLY[:-1]+"+00:00",EARLY[:-1]+".1234567Z",
                      EARLY.replace("T"," "),EARLY+"\n","2026-12-30T08:00:02Z",
                      "2026-12-31T07:59:59.999999Z","2026-12-31T08:30:00Z",LATE):
            yield "report_time","late",LATE,False,dict(SUMMARY,**{field:value}),False
    for req, end, good in (
        ("08:00:00","08:00:00",True),
        ("08:00:00","08:00:00.000001",True),
        ("08:29:59.999998","08:29:59.999999",True),
        ("08:29:59.999999","08:30:00",False),
        ("07:59:59.999999","08:00:00",False),
        ("08:00:01.000001","08:00:01",False),
        ("08:29:59","08:00:01",False),
        ("08:30:00","08:30:01",False),
    ):
        result = dict(SUMMARY,requested_utc="2026-12-31T"+req+"Z",retrieved_utc="2026-12-31T"+end+"Z")
        yield "report_boundary","late",LATE,False,result,good


def trial(allowed):
    groups,passed,errors = Counter(), Counter(), []
    for group,slot,at,used,summary,expected in _cases():
        groups[group] += 1
        args = deepcopy((slot,at,used,summary))
        label = f"{group}/{groups[group]}"
        try:
            got = allowed(*args)
        except Exception as exc:
            errors.append(label+"/"+type(exc).__name__)
            continue
        if args!=(slot,at,used,summary):
            errors.append(label+"/mutation")
        if got is not expected:
            errors.append(label+"/wanted_"+str(expected))
        else:
            passed["accepted" if got else "blocked"] += 1
    return dict(cases=sum(groups.values()),groups=dict(groups),outcomes=dict(passed),failures=errors)


def check_slots(allowed):
    result = trial(allowed)
    if result["failures"]:
        raise AssertionError(result["failures"][:16])
    return result
