"""Single-file equity listing dashboard. No network, third-party modules, or import-time I/O."""
from base64 import b64encode
from collections import Counter, defaultdict
from datetime import datetime, date, timedelta
from hashlib import sha256
from html import escape
from json import dumps
from pathlib import Path
from urllib.parse import urlsplit
import re

HERE=Path(__file__).resolve().parent
KINDS={"common","reit","adr","preferred","fund","other","unknown"}
PRICES={"close","delayed","holding","reference","none"}
CLEAN=re.compile(r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")
SLUG=re.compile(r"[a-z0-9][a-z0-9_.-]{0,95}",re.ASCII)
MONEY=re.compile(r"(?:0|[1-9][0-9]{0,31})(?:\.[0-9]{1,32})?",re.ASCII)
KNOWN_LINKS={"ThreeDays.html":"Three-day hold","Companies.html":"Companies","Lab.html":"$8 lab",
             "Holdings.html":"Public holdings","Participation.html":"Startups"}
FILINGS="sec_fsds_2026q3"
YEAR_END="2026-06-30"


def _text(x,limit=512):
    if not isinstance(x,str):
        return None
    s=CLEAN.sub(" ",x)
    return (s if len(s)<=limit else s[:limit-1]+"…") if s.strip() else None


def _notes(x):
    if isinstance(x,list):
        return [_text(item,2000) for item in x if _text(item,2000)]
    return [_text(x,2000)] if _text(x,2000) else []


def _utc(x):
    if not isinstance(x,str) or "T" not in x:
        return None
    try:
        dt=datetime.fromisoformat(x)
        if dt.utcoffset()!=timedelta(0):
            return None
        return dt.isoformat(timespec="seconds").replace("+00:00","Z")
    except (ValueError,OverflowError):
        return None


def _date(x):
    if isinstance(x,str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",x):
        try:
            return date.fromisoformat(x)
        except ValueError:
            pass
    return None


def _decimal(x,zero=False):
    if zero and type(x) is int and 0<=x<10**32:
        return str(x)
    if isinstance(x,str) and MONEY.fullmatch(x) and (zero or re.search("[1-9]",x)):
        return x
    return None


def _code(x,size):
    return x if isinstance(x,str) and len(x)==size and x.isascii() and x.isalpha() and x.isupper() else None


def _urls(urls):
    # Show public provenance as inert text, never visit it or embed a query or fragment.
    out=[]
    for x in urls if isinstance(urls,list) else []:
        try:
            if type(x) is not str or len(x)>4096 or CLEAN.search(x):
                continue
            parsed=urlsplit(x)
            host=parsed.hostname
            if parsed.scheme!="https" or not host or parsed.username or parsed.password or parsed.port not in (443,None):
                continue
            if not re.fullmatch(r"[A-Za-z0-9.-]+",host):
                continue
            text="https://"+host+parsed.path
            if text not in out:
                out.append(text)
        except (ValueError,UnicodeError):
            pass
    return out


def _source(s):
    if type(s) is not dict or type(s.get("source")) is not str or not SLUG.fullmatch(s["source"]):
        raise ValueError("Expected an ASCII source identifier")
    state=_text(s.get("status"))
    day=_date(s.get("asof"))
    return dict(source=s["source"],status=state if state in ("ok","partial","unavailable") else "unknown",
                asof=day.isoformat() if day else None,retrieved_utc=_utc(s.get("retrieved_utc")),
                scope=_text(s.get("scope"),1800),units=_notes(s.get("units")),
                terms=_notes(s.get("terms")),limitations=_notes(s.get("limitations")),
                sources=_urls(s.get("sources")),rows=s.get("rows") if type(s.get("rows")) is int and s["rows"]>=0 else None)


def _row(s,stamp,meta):
    if type(s) is not dict:
        raise ValueError("A listing must be an object")
    slug=s.get("source")
    if type(slug) is not str or not SLUG.fullmatch(slug):
        raise ValueError("Expected a source identifier on every listing")
    value_source=s.get("price_source")
    if value_source is not None and (type(value_source) is not str or not SLUG.fullmatch(value_source)):
        raise ValueError("Expected a price source identifier")
    value_source=value_source or slug
    day,previous=_date(s.get("asof")),_date(s.get("prior_asof"))
    price=_decimal(s.get("price"))
    currency=_code(s.get("currency"),3)
    mode=_text(s.get("price_kind"))
    kind=_text(s.get("kind"))
    why=None
    if mode=="none" and s.get("price") is None:
        why="No price supplied"
    elif mode not in PRICES or mode=="none":
        why="Value type unknown"
    elif not price:
        why="Missing amount" if s.get("price") is None else "Invalid amount"
    elif not currency:
        why="Currency unknown"
    elif not day:
        why="Date unknown"
    elif day>stamp:
        why="Date after snapshot"
    elif (not meta.get(slug) or meta[slug]["status"] in ("unavailable","unknown")
          or not meta.get(value_source) or meta[value_source]["status"] in ("unavailable","unknown")):
        why="Source unconfirmed"
    elif value_source=="sec_ftd" and (mode!="reference" or currency!="USD" or s.get("country")!="US"):
        why="Unconfirmed SEC reference"
    elif value_source.startswith("openfigi"):
        why="Inventory only"
    prior=_decimal(s.get("prior"))
    if why or mode not in ("close","delayed") or not prior or not previous or previous>=day:
        prior=previous=None
    volume=_decimal(s.get("volume"),True)
    if slug.startswith("openfigi") or value_source=="sec_ftd" or mode=="holding":
        volume=None
    r={k:_text(s.get(k)) for k in ("name","symbol","venue","sector","isin","issuer_id","timing")}
    r.update(source=slug,price_source=value_source if value_source!=slug else None,country=_code(s.get("country"),2),
             kind=kind if kind in KINDS else "unknown",
             price_kind=mode if mode in PRICES else "none",
             price=price if not why else None,currency=currency,
             asof=day.isoformat() if day else None,age=(stamp-day).days if day and day<=stamp else None,
             prior=prior,prior_asof=previous.isoformat() if previous else None,volume=volume,
             group="unpriced" if why else ("market" if mode in ("close","delayed") else "other"),
             why=why,conflict=False)
    financial=meta.get(FILINGS,{})
    usable=(slug=="us_directory" and r["country"]=="US" and r["issuer_id"]
            and financial.get("status") in ("ok","partial"))
    r["sector_source"]=FILINGS if usable and r["sector"] and s.get("sector_source")==FILINGS else None
    sales=(_decimal(s.get("revenue_usd")) if usable and kind=="common" and s.get("revenue_source")==FILINGS
           and s.get("revenue_period")==YEAR_END and date.fromisoformat(YEAR_END)<=stamp else None)
    r.update(revenue_usd=sales,revenue_period=YEAR_END if sales else None,revenue_source=FILINGS if sales else None)
    return r


def normalize(data):
    if type(data) is not dict or data.get("mode") not in ("observed","synthetic"):
        raise ValueError("Specify observed or synthetic mode")
    timestamp=_utc(data.get("generated_utc"))
    if not timestamp or type(data.get("rows")) is not list or type(data.get("sources")) is not list:
        raise ValueError("Provide UTC generation time, rows and source metadata lists")
    sources=[_source(s) for s in data["sources"]]
    index={s["source"]:s for s in sources}
    if len(index)!=len(sources):
        raise ValueError("A source identifier must be unique")
    if data["mode"]=="observed" and any(type(s) is dict and
            (s.get("synthetic") or s.get("fixture") or s.get("test_only") or s.get("mode") in ("synthetic","test","mock","fixture") or
             re.search(r"^(?:synthetic|mock|fixture|test)(?:$|[._-]|us$|il$|world$)|(?:^|[._-])(?:synthetic|fixture|mock)(?:[._-]|$)",
                       str(s.get("source","")),re.I))
            for items in (data["sources"],data["rows"]) for s in items):
        raise ValueError("Test records cannot be counted as observations")
    stamp=date.fromisoformat(timestamp[:10])
    rows=[_row(r,stamp,index) for r in data["rows"]]
    # A single issuer may have several share classes. Never display inconsistent annual totals.
    statements=defaultdict(set)
    for r in rows:
        if r["revenue_usd"]:
            n=r["revenue_usd"]
            statements[r["issuer_id"]].add(n.rstrip("0").rstrip(".") if "." in n else n)
    for r in rows:
        if r["revenue_usd"] and len(statements[r["issuer_id"]])!=1:
            r.update(revenue_usd=None,revenue_period=None,revenue_source=None)
    bucket=defaultdict(list)
    for i,r in enumerate(rows):
        if r["price"] and r["symbol"]:
            venue=r["venue"] if r["venue"] and r["venue"].lower() not in ("unknown","other","n/a") else ("unknown",r["source"])
            key=(r["country"],venue,r["symbol"],r["asof"],r["price_kind"],r["currency"])
            bucket[key].append(i)
    for group in bucket.values():
        if len(group)>1 and len({rows[i]["price"].rstrip("0").rstrip(".") if "." in rows[i]["price"] else rows[i]["price"] for i in group})>1:
            for i in group:
                rows[i]["conflict"]=True
    for slug in sorted({s for r in rows for s in (r["source"],r["price_source"]) if s}-set(index)):
        sources.append(_source(dict(source=slug,limitations=["No source metadata supplied."])))
    return dict(mode=data["mode"],generated_utc=timestamp,rows=rows,sources=sources)


def _hash(s):
    return b64encode(sha256(s.encode("utf8")).digest()).decode("ascii")


def _safe_json(data):
    # The HTML parser recognizes an end tag even inside an inert script of type JSON.
    text=dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":"))
    return text.translate({ord(c):"\\u%04x"%ord(c) for c in "<>&\u2028\u2029"})


def render(data):
    """Render normalized rows and source metadata. Does not read source files or fetch data."""
    block=normalize(data)
    markup=(HERE/"shell.html.in").read_text(encoding="utf8")
    css=(HERE/"world.css").read_text(encoding="utf8").strip()
    js=(HERE/"world.js").read_text(encoding="utf8").strip()
    if re.search(r"</(?:style|script)",css+js,re.I):
        raise ValueError("Invalid static asset")
    mode=block["mode"]
    notice=('<p class="fixture" role="note">Synthetic preview · Invented examples only. No market observations.</p>'
            if mode=="synthetic" else "")
    counts=Counter(r["group"] for r in block["rows"])
    related=data.get("related",[])
    if type(related) is not list or any(type(k) is not str or k not in KNOWN_LINKS for k in related):
        raise ValueError("Unsupported related report")
    links="".join(f'<a href="{name}">{KNOWN_LINKS[name]}</a>' for name in dict.fromkeys(related))
    top="".join(f'<a href="{name}">{KNOWN_LINKS[name]}</a>'
                for name in ("Holdings.html","Participation.html") if name in related)
    attribution="".join('<p class="credit"><b>Taiwan data credit</b> '+escape(terms)+'</p>'
                        for s in block["sources"] if s["source"]=="twse" for terms in s["terms"])
    fields=dict(css=css,js=js,cssHash=_hash(css),jsHash=_hash(js),notice=notice,links=links,
                top=top,navclass="has-related" if top else "",
                mode="Synthetic preview" if mode=="synthetic" else "Offline snapshot",
                stamp=escape(block["generated_utc"].replace("T"," ").replace("Z"," UTC")),
                total=f'{len(block["rows"]):,}',market=f'{counts["market"]:,}',
                other=f'{counts["other"]:,}',unpriced=f'{counts["unpriced"]:,}',snapshot=_safe_json(block),
                attribution=attribution)
    return re.sub(r"@@([A-Za-z]+)@@",lambda m:fields[m[1]],markup)
