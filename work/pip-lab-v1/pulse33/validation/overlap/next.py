"""Predeclared prospective comparison for 30 to 31 December 2026.

Use exact TW/XTAI symbol and name on two distinct dated TWSE lists. A common
share needs two positive TWD closes and no embedded prior. Even a successful
comparison cannot verify continuity, produce returns or authorize orders.
All exercises in check_pair are fictional and perform no file or network I/O.
FirstNext.txt preserves the original row-only interpretation of full-width
symbols. The revision treats malformed symbol text as a batch structure error.
"""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
import re


DAYS = ("2026-12-30","2026-12-31")
FIELDS = frozenset("country venue name symbol currency kind price price_kind "
                   "asof prior prior_asof source".split())


def eligible(x):
    price = x["price"]
    return (re.fullmatch(r"[1-9][0-9]{3}",x["symbol"]) is not None
            and not x["symbol"].startswith(("91","92"))
            and x["kind"]=="common" and x["currency"]=="TWD"
            and x["price_kind"]=="close"
            and x["prior"] is None and x["prior_asof"] is None
            and type(x["name"]) is str and x["name"].isprintable()
            and bool(x["name"]) and x["name"].strip()==x["name"]
            and type(price) is str
            and re.fullmatch(r"(?:0|[1-9][0-9]{0,12})(?:\.[0-9]{1,8})?",price) is not None
            and Decimal(price)>0)


def independent(first,second):
    """Return None for a batch error or the set of comparable stock codes."""
    groups = []
    for d,rows in zip(DAYS,(first,second),strict=True):
        if type(rows) is not list or not rows:
            return None
        symbols = set()
        group = set()
        for x in rows:
            if type(x) is not dict or not FIELDS.issubset(x):
                return None
            k = x["symbol"]
            if (type(k) is not str or k in symbols or x["asof"]!=d or x["source"]!="twse"
                    or not (4<=len(k)<=6 and k.isascii() and k.isalnum() and k.upper()==k)
                    or (x["country"],x["venue"])!=("TW","XTAI")):
                return None
            symbols.add(k)
            if eligible(x):
                group.add((k,x["name"]))
        groups.append(group)
    return {k for k,_ in groups[0].intersection(groups[1])}


def challenges():
    def fictional(side,number):
        return dict(country="TW",venue="XTAI",source="twse",symbol=str(7000+number),
                    name="Fictional "+str(number),kind="common",currency="TWD",
                    price="9.50" if number==1 or not side else "10.125",
                    price_kind="close",prior=None,prior_asof=None,asof=DAYS[side])
    def sample():
        return [[fictional(side,i) for i in (1,2,3)] for side in (0,1)]
    a,b = sample()
    yield "equal and changed, reordered",a,list(reversed(b))
    yield "same date",a,deepcopy(a)
    yield "reversed dates",b,a
    yield "both missing",[],[]
    yield "no common identifiers",a[:1],b[1:]
    yield "lost and added",a[:2],b[1:]
    yield "same name on different symbols",a[:1],[b[0]|{"symbol":"9876"}]
    yield "mixed categories",a,[b[1]|{"kind":"fund"},b[2],b[0]|{"name":"Renamed"}]
    yield "unsupported source",a[:1],[b[0]|{"source":"other"}]
    for side in (0,1):
        label = ("first","second")[side]+" "
        rows = sample()
        rows[side] = []
        yield label+"empty",*rows
        for field in sorted(FIELDS):
            rows = sample()
            del rows[side][1][field]
            yield label+"absent "+field,*rows
        for field,values in [
            ("country",["US"]),("venue",["OTC"]),("source",["other"]),
            ("asof",[DAYS[1-side],"20261230","2027-01-01",None]),
            ("price",[None,True,0,1.5,"0","-1","NaN","Infinity","1e2"," 1"]),
            ("price_kind",["none","open"]),("currency",[None,"USD"]),
            ("name",["","Renamed","Fictional 2 "]),("kind",["fund","preferred"]),
            ("prior",[False,"9.50"]),("prior_asof",[DAYS[0],""]),
            ("symbol",["9898",None,7002,"7002 ","7002a","700","1234567"])]:
            for i,v in enumerate(values):
                rows = sample()
                rows[side][1][field] = v
                yield label+field+" "+str(i),*rows
        for change in ({},{"currency":None}):
            rows = sample()
            rows[side].append(rows[side][1]|change)
            yield label+"duplicate "+str(bool(change)),*rows
    for k in ("0042","9101","9201","9876A","98765","７００２","9300","9099"):
        rows = sample()
        for items in rows:
            items[1]["symbol"] = k
        yield "class "+k,*rows
    for name,edits in [
        ("both blank",dict(name="  ")),("both padded",dict(name=" Padded")),
        ("control in name",dict(name="Stock\tName")),("both fund",dict(kind="fund")),
        ("both foreign",dict(currency="USD")),("both withheld",dict(price=None,price_kind="none")),
        ("extra flags ignored",dict(action_clear=True,verified=True)),
        ("flags cannot rescue",dict(verified=True,price=None,volume=100))]:
        rows = sample()
        for items in rows:
            items[1].update(edits)
        yield name,*rows


def check_pair(pair):
    counts = Counter()
    for label,first,second in challenges():
        expected = independent(first,second)
        wanted = expected or set()
        x,y = deepcopy((first,second))
        result = pair(x,y)
        if (x,y)!=(first,second):
            raise ValueError(label+" mutated inputs")
        if not (result["research_only"] is True and result["returns"]==[] and
                all(type(result[key]) is int and result[key]==0 for key in ("orders","verified_pairs"))):
            raise ValueError(label+" exceeded candidate scope")
        candidates = result["candidates"]
        reasons = result["reasons"]
        if (result["status"]!=("matched" if wanted else "withheld")
                or type(candidates) is not list or len(candidates)!=len(wanted) or set(candidates)!=wanted):
            raise ValueError(f"{label} expected {sorted(wanted)} got {candidates} / {result['status']}")
        if (type(reasons) is not dict or
                any(type(k) is not str or not k or type(v) is not int or v<0 for k,v in reasons.items())
                or (not wanted and not sum(reasons.values()))):
            raise ValueError(label+" invalid reasons")
        if expected is not None:
            scope = {row["symbol"] for row in first+second}
            if sum(reasons.values())+len(wanted)!=len(scope):
                raise ValueError(label+" incomplete coverage")
        counts["invalid_batch" if expected is None else "matched" if expected else "empty_match"]+=1
    return dict(synthetic_cases=sum(counts.values()),**counts,verified_pairs=0,returns=[],orders=0,
                research_only=True)
