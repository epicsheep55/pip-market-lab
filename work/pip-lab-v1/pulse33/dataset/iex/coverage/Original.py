"""Isolated offline quote parser declarations from 9ee25453. No transport."""
import datetime as dt
from decimal import Decimal as D
import json
import re

PRIMARY = {s:"XNAS" for s in "AAPL ABAT ALMU AMD AMST AMZN GOOG GOOGL LGHL MSFT NVDA ONCY QNME RAVE TSEM TULP".split()}

PRIMARY.update(TEVA="XNYS",SPY="ARCX",VNQ="ARCX")

SYMBOLS=tuple(sorted(PRIMARY))

STAMP=re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?(?:Z|\+00:00)")

SECOND=1_000_000_000

MAX_AGE=90*SECOND

def count_ns(label):
    if type(label) is not str or not (match:=STAMP.fullmatch(label)):
        raise ValueError("Use a full UTC source clock")
    whole,tail=match.groups()
    base=dt.datetime.fromisoformat(whole).replace(tzinfo=dt.UTC)
    return int(base.timestamp())*SECOND + int((tail or "").ljust(9,"0"))

def stamp(ns):
    sec,fraction=divmod(ns,SECOND)
    return dt.datetime.fromtimestamp(sec,dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.")+f"{fraction:09d}Z"

def unique(pairs):
    if len(set(k for k,_ in pairs))!=len(pairs):
        raise ValueError("Repeated field")
    return dict(pairs)

def bad_number(_):
    raise ValueError("Non-finite number")

def decode(raw):
    if type(raw) is not bytes or not 2<=len(raw)<=2_000_000:
        raise ValueError("Unexpected size")
    obj=json.loads(raw.decode("utf-8"),parse_constant=bad_number,parse_float=D,object_pairs_hook=unique)
    if type(obj) is not dict:
        raise ValueError("Expected a quote or news object")
    return obj

def clock_check(seen_ns):
    if type(seen_ns) is not int or not 946684800*SECOND<=seen_ns<4102444800*SECOND:
        raise ValueError("Expected a receipt in UTC nanoseconds")

def value(x):
    if type(x) not in (D,int,float):
        raise ValueError("Missing price")
    p=D(str(x))
    if not p.is_finite() or not D("0.000001")<=p<=D("10000000") or p.as_tuple().exponent< -10:
        raise ValueError("Price outside range")
    return p

def parse_quotes(payload,seen_ns):
    clock_check(seen_ns)
    if type(payload) is not dict or payload.get("feed","iex")!="iex" or any(k in payload for k in ("error","message","code")):
        raise ValueError("Unexpected response")
    q=payload.get("quotes")
    if type(q) is not dict or set(q).difference(SYMBOLS):
        raise ValueError("Unexpected symbols")
    rows=[]
    for symbol in SYMBOLS:
        part=q.get(symbol)
        row=dict(symbol=symbol,country="US",primary=PRIMARY[symbol],currency="USD",venue="IEX",
                 status="missing",eligible=False)
        rows.append(row)
        if symbol not in q:
            continue
        if type(part) is not dict or part.get("S",symbol)!=symbol or part.get("symbol",symbol)!=symbol or part.get("currency","USD")!="USD" or part.get("feed","iex")!="iex" or part.get("country","US")!="US":
            row["status"]="identity"
            continue
        if part.get("ax")!="V" or part.get("bx")!="V":
            row["status"]="venue"
            continue
        try:
            published=count_ns(part.get("t"))
        except (ValueError,TypeError,OverflowError, OSError):
            row["status"]="time"
            continue
        lag=seen_ns-published
        row.update(source_utc=stamp(published),age_ms=lag//1_000_000)
        if lag<0 or lag>MAX_AGE:
            row["status"]="future" if lag<0 else "old"
            continue
        try:
            bid=value(part.get("bp"))
            ask=value(part.get("ap"))
            if bid>=ask:
                raise ValueError("Crossed or locked quote")
            if not all(type(part.get(k))is int and 0<part[k]<=1_000_000_000 for k in ("bs","as")):
                raise ValueError("No confirmed size")
        except (TypeError,ValueError,ArithmeticError,OverflowError):
            row["status"]="price or depth"
            continue
        conditions=part.get("c")
        if type(conditions) is not list or not conditions or not all(type(s)is str and s in ("R","@") for s in conditions):
            row["status"]="condition unverified"
            continue
        row.update(status="recent IEX",bid=format(bid,"f"),ask=format(ask,"f"),
                   spread_bps=format((D(20000)*(ask-bid)/(ask+bid)).quantize(D(".01")),"f"),
                   bid_round_lots=part["bs"],ask_round_lots=part["as"])
    return dict(research_only=True,orders=0,source="Alpaca IEX only",observed_utc=stamp(seen_ns),
        requested=len(rows),received=len(q),recent=sum(row["status"]=="recent IEX" for row in rows),rows=rows)
