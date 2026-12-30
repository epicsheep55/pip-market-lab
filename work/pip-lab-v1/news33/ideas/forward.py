"""Sealed analytical contract for artificial, previously verified inputs. No data retrieval."""
from bisect import bisect_right
from datetime import date, datetime
from fractions import Fraction
from hashlib import sha256
import json
import re

BUDGET = 1000
FIXED = 1
RATE = Fraction(5,10000)
LAG = 5
MARKET = "SPY"


def require(test, message):
    if not test:
        raise ValueError(message)


def day(text):
    require(type(text) is str and re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}",text), "ISO date")
    return date.fromisoformat(text)


def instant(text):
    require(type(text) is str and re.fullmatch(
        "[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z",text), "whole-second UTC")
    return datetime.fromisoformat(text)


def security(x):
    return type(x) is str and 0<len(x)<=128 and x.isprintable() and x.strip()==x


def display(q):
    units = round(q*10**8)
    dollars, tiny = divmod(abs(units),10**8)
    return ("-" if units<0 else "") + f"{dollars}.{tiny:08d}"


def digest(value):
    encoded = json.dumps(value,ensure_ascii=False,separators=(",",":"),
                         sort_keys=True,allow_nan=False).encode("utf8")
    return sha256(encoded).hexdigest()


def net(start,end):
    return (BUDGET-FIXED)/(1+RATE)*end/start*(1-RATE)-FIXED-BUDGET


def originals(events):
    raw,groups = {},{}
    for e in events:
        require(type(e) is dict,"event object")
        a = e.get("accession")
        require(type(a) is str and re.fullmatch("[0-9]{10}-[0-9]{2}-[0-9]{6}",a),"accession")
        require(type(e.get("form")) is str and bool(e["form"]),"form")
        require(a not in raw or digest(raw[a])==digest(e),"conflicting accession")
        raw[a]=e
        if e["form"]!="10-Q":
            continue
        require(type(e.get("issuer")) is str and re.fullmatch("sec:cik:[0-9]{10}",e["issuer"])
                and int(e["issuer"][-10:])>0,"primary CIK")
        period, filed = day(e.get("period")),day(e.get("filed"))
        require(period<=filed,"period after filing")
        observed = instant(e.get("seen_utc"))
        k = e["issuer"],period
        order = observed,filed,a
        if k not in groups or order<groups[k][0]:
            groups[k]=(order,e)
    return sorted((e for _,e in groups.values()),key=lambda e:e["accession"])


def index(bars,calendar):
    out = {}
    for bar in bars:
        require(type(bar) is dict and security(bar.get("security")),"bar identity")
        k = bar["security"],day(bar.get("session"))
        require(k[1] in calendar,"bar outside calendar")
        p = bar.get("adjusted_close")
        valid = (type(p) is str and len(p)<=80 and re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?",p)
                 and Fraction(p)>0 and bar.get("currency")=="USD")
        value = Fraction(p) if valid else None
        if k in out and out[k] != value:
            value = None  # Conflicting evidence stays unavailable.
        out[k]=value
    return out


def one(e,dates,marks,values):
    result = dict(accession=e["accession"], issuer=e["issuer"], period=e["period"],
                  status=None, entry=None, exit=None, stock_net=None, benchmark_net=None, excess=None)
    def hold(reason):
        return dict(result,status=reason)

    seen = instant(e["seen_utc"])
    published = instant(e["published_utc"]) if e.get("published_utc") is not None else None
    filed = day(e["filed"])
    if filed>seen.date() or (published is not None and published>seen):
        return hold("inconsistent_clock")
    if e.get("point_in_time") is not True or e.get("membership_asof") is None:
        return hold("membership_unverified")
    if instant(e["membership_asof"])>seen:
        return hold("late_membership")
    if not security(e.get("security")) or e["security"]==MARKET:
        return hold("identity_unverified")
    known = max(filed,seen.date(),published.date() if published else filed)
    if not dates or dates[0]>known:
        return hold("calendar_start_unverified")
    i = bisect_right(dates,known)
    if i>=len(dates):
        return hold("no_later_session")
    result["entry"] = dates[i].isoformat()
    if i+LAG>=len(dates):
        return hold("no_fifth_exit")
    result["exit"] = dates[i+LAG].isoformat()
    if any((b-a).days>7 for a,b in zip(dates[i-1:i+LAG],dates[i:i+LAG+1])):
        return hold("calendar_gap")
    changes = []
    for label,s in (("stock",e["security"]),("benchmark",MARKET)):
        first = marks.get((s,dates[i]))
        last = marks.get((s,dates[i+LAG]))
        if first is None or last is None:
            return hold(label+("_entry_missing" if first is None else "_exit_missing"))
        changes.append(net(first,last))
    stock,bench = changes
    values.append((stock,stock-bench))
    return dict(result,status="scored",stock_net=display(stock),benchmark_net=display(bench),
                excess=display(stock-bench))


def _evaluate(events,sessions,bars):
    dates = [day(d) for d in sessions]
    require(all(a<b for a,b in zip(dates,dates[1:])),"unordered or duplicate sessions")
    selected = originals(events)
    marks = index(bars,set(dates))
    values=[]
    rows=[one(e,dates,marks,values) for e in selected]
    n=len(values)
    complete=bool(n) and n==len(selected)
    average=sum(v for v,_ in values)/n if complete else None
    excess=sum(v for _,v in values)/n if complete else None
    wins=sum(v>0 for _,v in values)
    result=dict(events=len(rows),measured=n,missing=len(rows)-n,
                mean_net=display(average) if complete else None,
                mean_excess=display(excess) if complete else None,
                wins=wins if complete else None,
                passed=(average>0 and excess>0 and 2*wins>n) if complete else None)
    return dict(rows=rows,summary=result)


def study(events,sessions,bars):
    """Low-level arithmetic for already checked inputs. Use sealed_study for tests."""
    return _evaluate(events,sessions,bars)["rows"]


def sealed_study(events,sessions,bars,enrollment_sha256,calendar_sha256):
    """Out-of-band fingerprints must predate scoring. Self-issued pins do not prove history."""
    require(type(events) is list and digest(events)==enrollment_sha256,"changed roster")
    require(type(sessions) is list and digest(sessions)==calendar_sha256,"changed calendar")
    return _evaluate(events,sessions,bars)
