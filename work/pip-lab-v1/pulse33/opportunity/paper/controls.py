"""All times, prices and quantities below are invented. No packet access."""
from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path

R=run_path(str(Path(__file__).with_name("receipt.py")))


def invented(phase):
    minute="38" if phase=="entry" else "53"
    prefix="2026-12-30T17:"+minute+":"
    source=prefix+"05Z"
    def q(**changes):
        return dict({"bp":D("99.999"),"ap":D("100.001"),"bs":2,"as":3,
                     "ax":"V","bx":"V","c":["R"],"z":"C","t":source},**changes)
    quotes=dict(AAPL=q(ap=D("100.0010000001")),AMD=q(bp=D("199.998"),ap=D("200.002")),
                AMZN=q(),TSEM=q(bp=799,ap=801),GOOG=q(bp=799,ap=D("801.0000000001")),
                GOOGL=q(t=prefix+"04.999999999Z"),NICE=q(ax="P"),
                LGHL=q(c=["R","R"]),TULP=q(z="A"),TEVA=q(z="A"),SPY=q(z="B"),VNQ=q(z="B"))
    return dict(mode=phase,orders=0,research_only=True,server="Alpaca Trading Paper",feed="iex",
                currency="USD",symbols=list(R["Q"]["SYMBOLS"]),plan_sha256=R["PLAN"],
                quote_rules_sha256=R["RULES"],started=prefix+"00Z",clock_utc=prefix+"01+00:00",
                clock_seen=prefix+"02Z",quote_start=prefix+"03Z",quote_seen=prefix+"10Z",
                is_open=True,in_window=True,quote_page={"quotes":quotes})


def run():
    validate,summary,fixed=R["validate"],R["summarize"],R["fixed_sale"]
    source=invented("entry")
    entry=validate(source,"entry")
    exit=validate(invented("exit"),"exit")
    assert summary(entry)["counts"]=={"pass":4,"spread over 25 bps":1,
        "too old for paper":1,"venue":1,"condition unverified":1,
        "listing or tape":1,"instrument under review":3,"missing":9}
    # All three best spreads display as 0.20, but AAPL is slightly wider.
    assert entry["spread_order"]==["AMD","AMZN","AAPL","TSEM"]
    assert entry["rows"]["TSEM"]["spread_bps_exact"]=="25"
    assert entry["rows"]["GOOGL"]["age_ns"]==5_000_000_001
    assert entry["rows"]["AMD"]["age_ns"]==5_000_000_000
    # Entry is a fact of the hypothetical case. No exit selection is used.
    assert fixed(entry,exit,"AMD",2_000_000)=="both_quote_checks_pass"
    assert fixed(entry,exit,"AMD",2_000_001)=="open_insufficient_bid"
    missing=invented("exit")
    del missing["quote_page"]["quotes"]["AMD"]
    later=validate(missing,"exit")
    assert later["spread_order"][0]=="AMZN"
    assert fixed(entry,later,"AMD",1)=="open_exit_withheld"
    changed=deepcopy(exit)
    changed["rows"]["AMD"]["source_utc"]=entry["rows"]["AMD"]["source_utc"]
    assert fixed(entry,changed,"AMD",1)=="open_source_not_newer"
    refused=0
    def reject(fn,*args):
        nonlocal refused
        try:
            fn(*args)
        except ValueError:
            refused+=1
        else:
            raise AssertionError("invalid mutation passed")
    for phase,deadline in (("entry","17:40:00Z"),("exit","17:55:00Z")):
        p=invented(phase)
        for changes in (
            {"mode":"check"},{"orders":False},{"research_only":1},{"unavailable":"hold"},
            {"server":"different"},{"feed":"sip"},{"currency":"ILS"},{"plan_sha256":"old"},
            {"quote_rules_sha256":"old"},{"symbols":p["symbols"][1:]},{"symbols":p["symbols"][::-1]},
            {"in_window":1},{"is_open":1},{"is_open":False},{"quote_seen":"2026-12-30T"+deadline},
            {"started":"2026-12-30T17:37:59.999999999Z"},{"clock_seen":"2026-12-30T17:37:59Z"},
            {"quote_start":p["started"]},{"quote_seen":p["clock_seen"]},
            {"clock_utc":p["quote_seen"][:-3]+"10.000000001Z"},
            {"quote_page":{"quotes":{"LUMI":{}}}},{"quote_page":{"quotes":{},"message":None}},
            {"quote_page":{"quotes":{},"feed":"sip"}},{"quote_page":None}):
            reject(validate,p|changes,phase)
        upper="2026-12-30T"+("17:39:59.999999999Z" if phase=="entry" else "17:54:59.999999999Z")
        just_before=upper.replace("59.999999999Z","59.999999998Z")
        boundary=p|dict(started=just_before,clock_seen=just_before,quote_start=just_before,
                        clock_utc=just_before,quote_seen=upper,quote_page={"quotes":{}})
        assert summary(validate(boundary,phase))["counts"]=={"missing":21}
    base="2026-12-30T17:38:"
    assert validate(source|dict(quote_seen=base+"31Z"),"entry")["market_clock_age_at_quote_ns"]==30*10**9
    reject(validate,source|dict(quote_seen=base+"31.000000001Z"),"entry")
    reject(validate,source|dict(clock_utc="2026-12-30T17:37:31.999999999Z"),"entry")
    for invalid in (True,0,-1,1.0,D("1"),10**15+1,3_000_001):
        reject(fixed,entry,exit,"AMD",invalid)
    for stamp in ("17:51:09.999999999Z","17:55:10.000000001Z"):
        reject(fixed,entry,exit|dict(receipt_utc="2026-12-30T"+stamp),"AMD",1)
    for wire in (b'{"quotes":{},"quotes":{}}',b'{"a":NaN}',b'{"a":Infinity}',b'[]'):
        reject(R["decode"],wire)
    assert R["decode"](b'{"bp":100.0000000001}')["bp"]==D("100.0000000001")
    return {"malformed_rejected":refused,"ordering_check":True,"held_exit":True,
            "raw_age_trap":True,"raw_spread_trap":True,"observations":0,"orders":0}
