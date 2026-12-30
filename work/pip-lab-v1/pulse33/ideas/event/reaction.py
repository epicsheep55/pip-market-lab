"""Read-only, receipt-bound US announcement windows, no provider or order APIs."""
from bisect import bisect_right
from collections import Counter
from datetime import datetime, date, timedelta
from fractions import Fraction
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit

KEY = ("country","venue","symbol","instrument_id")
BENCH = ("US","ARCX","SPY","benchmark:SPY")
CATEGORIES = {"earnings","guidance","contract","deal","capital","dividend","people",
              "legal","regulatory","operations","risk"}
FIELDS = {"id","issuer","listings","category","headline","fact","watch","url","source",
          "published_date","published_utc","seen_utc","related_date","supersedes"}


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def text(v):
    return type(v) is str and 0<len(v)<=240 and v==v.strip() and v.isprintable()


def digest(obj):
    return sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"),
                             allow_nan=False).encode("utf8")).hexdigest()


def stamp(t):
    require(type(t) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z",t),
            "whole-second UTC required")
    return datetime.fromisoformat(t)


def day(d):
    require(type(d) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",d),"ISO date required")
    return date.fromisoformat(d)


def identity(r):
    require(type(r) is dict and all(text(r.get(k)) for k in KEY),"incomplete listing key")
    return tuple(r[k] for k in KEY)


def documents(events):
    by_id={}
    by_url={}
    for e in events:
        require(type(e) is dict and set(e)==FIELDS,"event schema")
        id_=e["id"]
        require(text(id_) and re.fullmatch(r"[a-z0-9-]{1,64}",id_),"event ID")
        require(id_ not in by_id or digest(by_id[id_])==digest(e),"conflicting document ID")
        for k in ("source","issuer","url","headline","fact","watch","category"):
            require(text(e[k]),"missing event field")
        loc=urlsplit(e["url"])
        require(loc.scheme=="https" and loc.hostname and not loc.username and not loc.password,"source URL")
        require(type(e["listings"]) is list,"listing evidence")
        for field in ("seen_utc","published_utc"):
            if e[field] is not None:
                stamp(e[field])
        keys=set()
        for listing in e["listings"]:
            k=identity(listing)
            require(set(listing)==set(KEY) and k not in keys,"ambiguous listing")
            keys.add(k)
        url=loc._replace(fragment="").geturl()
        claim=(e["issuer"],tuple(sorted(keys)))
        if e["category"] in CATEGORIES:
            require(url not in by_url or by_url[url]==claim,"inconsistent source attribution")
            by_url[url]=claim
        by_id[id_]=e
    return [by_id[k] for k in sorted(by_id)]


def net(first,last):
    charge=Fraction(5,10000)
    return Fraction(999,1)/(1+charge)*last/first*(1-charge)-1001


def display(q):
    ticks=round(q*100000000)
    return ("-" if ticks<0 else "")+f"{abs(ticks)//100000000}.{abs(ticks)%100000000:08d}"


def index_quotes(bars,schedule,cutoff):
    prices={}
    for bar in bars:
        key=identity(bar)
        t=stamp(bar.get("close_utc"))
        require(t in schedule and t<=cutoff,"quote outside observed calendar")
        value=bar.get("price")
        usable=(bar.get("currency")=="USD" and bar.get("price_kind")=="close"
                and text(value) and len(value)<=80
                and re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?",value)
                and Fraction(value)>0)
        price=Fraction(value) if usable else None
        if (key,t) in prices and prices[key,t]!=price:
            price=None
        prices[key,t]=price
    return prices


def measure(e,listing,duplicate,verified,sessions,clocks,dates,price,cutoff):
    out=dict(id=e["id"],listing=listing,status=None,entry=None,exit=None,
             stock_net=None,benchmark_net=None,excess=None)
    def hold(reason):
        return dict(out,status=reason)
    if duplicate:
        return hold("duplicate_source")
    if e["supersedes"] is not None:
        return hold("correction")
    if e["category"] not in CATEGORIES or not listing:
        return hold("outside_issuer_scope")
    k=identity(listing)
    if k[0]!="US":
        return hold("outside_us_calendar")
    if not re.fullmatch("sec:cik:[0-9]{10}",k[3]) or int(k[3][-10:])==0:
        return hold("unknown_issuer")
    if e["published_utc"] is None or e["seen_utc"] is None:
        return hold("clock_unknown")
    release,seen=stamp(e["published_utc"]),stamp(e["seen_utc"])
    native=day(e["published_date"])
    if not ((release-timedelta(hours=12)).date()<=native<=(release+timedelta(hours=14)).date()):
        return hold("publication_date_conflict")
    if release>seen or seen>cutoff:
        return hold("outside_cutoff")
    if k not in verified or verified[k][1]!="common" or verified[k][0]>seen:
        return hold("unverified_at_receipt")
    i=bisect_right(dates,max(native,seen.date()))
    if not i:
        return hold("no_anchor")
    if i>=len(sessions):
        return hold("no_entry_session")
    out["entry"]=sessions[i]
    if i+1>=len(sessions):
        return hold("no_exit_session")
    out["exit"]=sessions[i+1]
    if clocks[i+1]>cutoff:
        return hold("not_yet_observed")
    if any((dates[j]-dates[j-1]).days>7 for j in (i,i+1)):
        return hold("calendar_gap")
    changes=[]
    for label,asset in (("stock",k),("benchmark",BENCH)):
        start=price.get((asset,clocks[i]))
        end=price.get((asset,clocks[i+1]))
        if start is None or end is None:
            return hold(label+("_entry_unknown" if start is None else "_exit_unknown"))
        changes.append(net(start,end))
    stock,benchmark=changes
    return dict(out,status="scored",stock_net=display(stock),benchmark_net=display(benchmark),
                excess=display(stock-benchmark))


def windows(events,members,sessions,bars,cutoff_utc,event_pin,member_pin,session_pin):
    """A pinned session schedule may extend beyond the observation cutoff. Bars may not."""
    for value,pin in ((events,event_pin),(members,member_pin),(sessions,session_pin)):
        require(type(value) is list and digest(value)==pin,"changed precommitted inputs")
    cutoff=stamp(cutoff_utc)
    docs=documents(events)
    verified={}
    for member in members:
        k=identity(member)
        require(k not in verified,"repeated membership")
        verified[k]=(stamp(member.get("verified_utc")),member.get("kind"))
    closes=[stamp(t) for t in sessions]
    dates=[t.date() for t in closes]
    require(dates==sorted(set(dates)),"calendar must have strictly increasing session dates")
    prices=index_quotes(bars,set(closes),cutoff)
    rows=[]
    seen_urls=set()
    for e in sorted(docs,key=lambda d:(d["seen_utc"] is None,d["seen_utc"] or "",d["id"])):
        url=urlsplit(e["url"])._replace(fragment="").geturl()
        duplicate=e["category"] in CATEGORIES and url in seen_urls
        if e["category"] in CATEGORIES and e["supersedes"] is None:
            seen_urls.add(url)
        for listing in sorted(e["listings"],key=identity) or [None]:
            rows.append(measure(e,listing,duplicate,verified,sessions,closes,dates,prices,cutoff))
    counts=Counter(r["status"] for r in rows)
    summary=dict(submitted=len(events),documents=len(docs),exact_copies=len(events)-len(docs),
                 rows=len(rows),scored=counts["scored"],unmeasured=len(rows)-counts["scored"],
                 statuses=dict(sorted(counts.items())))
    return dict(research_only=True,orders=0,summary=summary,rows=rows)
