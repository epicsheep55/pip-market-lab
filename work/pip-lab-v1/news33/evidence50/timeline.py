"""Immutable disclosure timeline. Work only with the passed observations and frozen local pins."""
from datetime import date
from pathlib import Path
import re
import runpy
import unicodedata
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
_CLOCK = runpy.run_path(str(HERE / "controls/clock.py"))
_FIELDS = frozenset(("id issuer listings category headline fact watch url source "
                     "published_date published_utc seen_utc related_date supersedes").split())
_CATEGORIES = frozenset(("earnings guidance contract deal capital dividend people legal "
                         "filing regulatory halt macro operations risk").split())
_LISTING = ("country", "venue", "symbol", "instrument_id")
_BULK = "https://www.sec.gov/files/dera/data/financial-statement-data-sets/2026q3.zip"
_BULK_IDS = frozenset("us-" + s + "-fy26-10k" for s in ("tulp","almu","abat","amst","qnme","rave"))
_HALT = "https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts"
_HALT_IDS = frozenset(("us-oncy-20261229-m1","us-lghl-20261229-m1"))
_TRACKING = {"fbclid","gclid","msclkid","mc_cid","mc_eid"}


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _text(s):
    _need(type(s) is str and 1 <= len(s) <= 240 and s.strip() == s and
          all(c.isprintable() or unicodedata.category(c) == "Zs" for c in s) and
          not re.search(r"<\s*/?\s*[A-Za-z!?][^>]*>",s), "invalid plain text")
    return s


def _slug(s):
    _need(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", _text(s)), "invalid event id")


def _percent(s):
    _need(not re.search(r"%(?![a-fA-F0-9]{2})",s), "bad URL escape")

    def decode(part):
        code=int(part.group()[1:],16)
        _need(code>=32 and code!=127 and code!=92,"escaped control or backslash in URL")
        char=chr(code)
        return char if re.fullmatch(r"[a-zA-Z0-9._~-]",char) else part.group().upper()

    return re.sub(r"%[0-9a-fA-F]{2}",decode,s)


def _url(s):
    """Key only. Never open URLs and never replace the operator's original evidence link."""
    _need("\\" not in s and not any(c.isspace() for c in s), "unsafe source URL")
    p=urlsplit(s)
    _need(p.scheme=="https" and p.hostname and "@" not in p.netloc and p.port in (443,None)
          and not p.netloc.endswith(":"), "expected an HTTPS document URL")
    host=p.hostname.lower().removesuffix(".")
    _need("." in host and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",part)
                              for part in host.split(".")), "invalid source host")
    normalized=[]
    for segment in _percent(p.path or "/").split("/")[1:]:
        if segment=="..":
            if normalized:
                normalized.pop()
        elif segment!=".":
            normalized.append(segment)
    if normalized and p.path.endswith(("/.","/..")):
        normalized.append("")
    path="/"+"/".join(normalized)
    query=[]
    for param in _percent(p.query).split("&"):
        k=param.split("=",1)[0].casefold()
        if param and not k.startswith("utm_") and k not in _TRACKING:
            query.append(param)
    return (host,path,"&".join(query))


def _listings(event):
    items=event["listings"]
    _need(type(items) is list,"listings must be a list")
    keys=set()
    for row in items:
        _need(type(row) is dict and row.keys()==set(_LISTING), "bad listing shape")
        key=tuple(_text(row[k]) for k in _LISTING)
        _need(key not in keys,"repeated listing in a single event")
        keys.add(key)
    return tuple(sorted(keys))


def _document(event,cutoff):
    _need(type(event) is dict and event.keys()==_FIELDS,"event fields")
    _slug(event["id"])
    if event["supersedes"] is not None:
        _slug(event["supersedes"])
    for field in ("issuer","category","headline","fact","watch","source","url"):
        _text(event[field])
    _need(event["category"] in _CATEGORIES,"unsupported category")
    _CLOCK["check"](event,cutoff)
    document=_url(event["url"])
    if document[:2]==_url(_BULK)[:2] or event["id"] in _BULK_IDS:
        _need(event["url"]==_BULK and event["id"] in _BULK_IDS,"unregistered bulk record")
        document=runpy.run_path(str(HERE/"bundle.py"))["resolve"](event)
    elif document[:2]==_url(_HALT)[:2] or event["id"] in _HALT_IDS:
        _need(event["url"]==_HALT and event["id"] in _HALT_IDS,"unregistered halt observation")
        document=runpy.run_path(str(HERE/"bundle.py"))["resolve"](event)
    canonical=dict(event, listings=_listings(event), url=document)
    del canonical["seen_utc"]
    return canonical


def _feasible_bounds(row,seen):
    # A whole-second bound checks for contradictions in the chain. Never expose a
    # bound as an actual release time. Ordinal days avoid year-boundary overflow.
    def sec(t):
        return t.toordinal()*86400+t.hour*3600+t.minute*60+t.second
    if row["published_utc"] is not None:
        exact=sec(_CLOCK["stamp"](row["published_utc"]))
        return exact,exact
    native=date.fromisoformat(row["published_date"]).toordinal()*86400
    return native-14*3600,min(sec(_CLOCK["stamp"](seen)),native+36*3600-1)


def _chain(records,receipts):
    after={}
    roots=[]
    for uid,row in records.items():
        prior=row["supersedes"]
        if prior is None:
            roots.append(uid)
            continue
        _need(prior in records,"unknown superseded record")
        _need(prior not in after,"ambiguous competing corrections")
        original=records[prior]
        _need(row["issuer"]==original["issuer"] and row["listings"]==original["listings"],
              "correction across issuers or listing sets")
        _need(receipts[uid]>=receipts[prior],"correction received before its target")
        if row["published_utc"] is None or original["published_utc"] is None:
            _need(row["published_date"]>=original["published_date"],"unproved earlier correction date")
        after[prior]=uid
    count=0
    for uid in roots:
        earliest=None
        while uid is not None:
            lower,upper=_feasible_bounds(records[uid],receipts[uid])
            earliest=lower if earliest is None else max(earliest,lower)
            _need(earliest<=upper,"impossible publication sequence")
            uid=after.get(uid)
            count+=1
    _need(count==len(records),"cyclic correction history")
    return after


def audit(events, cutoff_utc):
    """Return one row per unique event as known by cutoff, sorted by first receipt then id.

    current and superseded refer only to the passed set of observations. The
    explicit_utc or date_only basis labels publication evidence. Availability
    always uses first receipt. Reject a future receipt even on a repeat.
    """
    cutoff=_CLOCK["stamp"](cutoff_utc)
    _need(type(events) in (list,tuple),"expected an array of events")
    records={}
    first={}
    owners={}
    for event in events:
        row=_document(event,cutoff)
        uid=row["id"]
        key=row["url"]
        _need(owners.setdefault(key,uid)==uid,"document URL assigned to conflicting event IDs")
        _need(records.setdefault(uid,row)==row,"event edit or conflicting ID")
        seen=event["seen_utc"]
        first[uid]=min(first.get(uid,seen),seen)
    after=_chain(records,first)
    answer=[]
    for uid in sorted(records,key=lambda i:(first[i],i)):
        child=after.get(uid)
        answer.append(dict(id=uid,state="superseded" if child else "current",
                           available_utc=first[uid],
                           time_basis="date_only" if records[uid]["published_utc"] is None else "explicit_utc",
                           superseded_by=child,superseded_utc=first.get(child)))
    return answer
