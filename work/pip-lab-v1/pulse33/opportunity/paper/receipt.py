"""Local, read-only paper quote replay. No endpoint, price collection or account access."""
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parents[1]/"operator"/"paper"
PLAN="ad68631e7887c19c9c651d893413e4e6b73db933dd08d9285bb8b5daa1fd2030"
RULES="5b1a83c7ac9fa479721a15abebe23433fefb5cfaea9f162ae90bbcf9b05e99f6"
Q=run_path(str(HERE/"quotes.py"))
ns=Q["ns"]
need=Q["require"]
S=Q["SECOND"]


def decode(data):
    def distinct(entries):
        d=dict(entries)
        need(len(d)==len(entries),"duplicate field")
        return d
    def reject(_):
        raise ValueError("nonfinite")
    need(type(data) is bytes and 1<len(data)<=2_000_000,"packet size")
    result=json.loads(data.decode("utf-8"),parse_float=Decimal,
                      parse_constant=reject,object_pairs_hook=distinct)
    need(type(result) is dict,"packet")
    return result


def validate(p,phase):
    """Apply packet envelope and quote checks to one in-memory packet."""
    need(type(p) is dict and phase in ("entry","exit") and p.get("mode")==phase,
         "mode")
    need(p.get("research_only") is True and type(p.get("orders")) is int and
         p["orders"]==0 and "unavailable" not in p,"incomplete observation")
    need(p.get("plan_sha256")==PLAN and p.get("quote_rules_sha256")==RULES,"plan or quote rules")
    need(p.get("server")=="Alpaca Trading Paper" and p.get("feed")=="iex"
         and p.get("currency")=="USD","paper feed")
    need(p.get("symbols")==list(Q["SYMBOLS"]),"fixed symbols")
    need(p.get("in_window") is True,"not in window")
    start,clock_seen,quote_start,seen=map(ns,(p.get("started"),p.get("clock_seen"),
                                          p.get("quote_start"),p.get("quote_seen")))
    need(start<=clock_seen<=quote_start<=seen,"local clock order")
    provider=ns(p.get("clock_utc"))
    need(abs(clock_seen-provider)<=30*S,"clock at observation")
    result=Q["screen"](p.get("quote_page"),phase=phase,start_utc=p.get("started"),
                       clock_utc=p["clock_utc"],is_open=p.get("is_open"),received_utc=p["quote_seen"])
    result.update(market_clock_skew_ns=clock_seen-provider,
                  market_clock_age_at_quote_ns=seen-provider,quote_duration_ns=seen-quote_start)
    return result


def summarize(result):
    states=Counter(row["status"] for row in result["rows"].values())
    order=result["spread_order"]
    need(sum(states.values())==21 and states["pass"]==len(order),"count")
    return dict(phase=result["phase"],observed_utc=result["receipt_utc"],
                roster=21,core=18,review_only=3,received=21-states["missing"],
                counts=dict(states),spread_order=order,
                quoted_core_pass=len(order),minimum_spread=order[0] if order else None,
                clock_skew_ns=result["market_clock_skew_ns"],
                provider_age_at_quote_ns=result["market_clock_age_at_quote_ns"],
                quote_duration_ns=result["quote_duration_ns"],research_only=True,orders=0)


def read_sealed(phase):
    """Only call after the operator explicitly releases a packet. No polling."""
    need(phase in ("entry","exit"),"phase")
    blob=(SOURCE/(phase.capitalize()+".json")).read_bytes()
    data=decode(blob)
    # Fingerprint only. Never import or execute the capture program.
    need(data.get("reader_sha256")==sha256((SOURCE/"reader.py").read_bytes()).hexdigest(),
         "unexpected collector revision")
    result=validate(data,phase)
    return dict(summarize(result),packet_sha256=sha256(blob).hexdigest()),result


def fixed_sale(entry,exit,symbol,microshares):
    """Check an externally fixed quantity without making a replacement selection."""
    need(type(microshares) is int and 0<microshares<=10**15,"invalid quantity")
    return Q["pair"](entry,exit,symbol,Fraction(microshares,10**6))
