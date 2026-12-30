"""Offline invented openings. No exit data, account access or collector."""
from copy import deepcopy
from itertools import permutations
import json
from pathlib import Path
from runpy import run_path

API=run_path(str(Path(__file__).resolve().with_name("verify.py")))
verify=API["verify"]


def utc(hhmmss):
    return "2026-12-30T"+hhmmss+"Z"


def article(key,names,time="18:23:00",revision=None):
    return dict(id=key,source="fiscal.ai",symbols=names.split(),created_at=utc(time),
                updated_at=utc(revision or time))


def opening(news=None,stock=("GOOG","GOOGL","AAPL","MSFT"),slot="a1"):
    minute,cut=API["SLOTS"][slot]
    def at(second):
        return utc(minute+":"+second)
    prices={}
    rows=[]
    for s in sorted(API["PANEL"]):
        if s not in stock:
            rows.append(dict(symbol=s,status="missing"))
            continue
        rows.append(dict(symbol=s,status="research price",bid="99.95",ask="100.05",
                         source_utc=at("04.000000000"),age_ms=1000))
        prices[s]={"t":at("04"),"bp":"99.95","ap":"100.05","bs":1,"as":1,"c":["R"],"z":"C"}
    return dict(slot=slot,orders=0,research_only=True,open=True,started=at("00"),checked=at("01"),
                provider=at("01"),news_seen=at("03"),requested=at("03.000000001"),seen=at("05"),
                news_page={"news":news if news is not None else [article(1,"GOOG",cut+":00")],"more":False},
                quote_page={"quotes":prices},screen={"open":True,"rows":rows},
                selection={"news":"GOOG","control":"AAPL","reason":"Synthetic"})


def change(p,s,**edits):
    row=next(r for r in p["screen"]["rows"] if r["symbol"]==s)
    row.update(edits)
    q=p["quote_page"]["quotes"][s]
    for field,key in [("source_utc","t"),("bid","bp"),("ask","ap")]:
        if field in edits:q[key]=edits[field]


def check():
    cases=0
    def tested(obj,expected=("GOOG","AAPL"),state="paired"):
        nonlocal cases
        data=deepcopy(obj)
        data["selection"]={"news":expected[0],"control":expected[1]}
        out=verify(json.dumps(data).encode(),obj["slot"])
        assert (out["news"],out["control"])==expected and out["state"]==state and out["agrees"], out
        data["selection"]={"news":"SPY","control":"VNQ"}
        mismatch=verify(json.dumps(data).encode(),obj["slot"])
        assert not mismatch["agrees"] and mismatch|{"agrees":True}==out
        cases+=1
    empty=(None,None)
    for slot,(_,cut) in API["SLOTS"].items():
        tested(opening(slot=slot))
        tested(opening([article(1,"GOOG",cut+":00.000000001")],slot=slot))
    tested(opening([]),empty,"no_candidate")
    tested(opening([article(1,"GOOG","18:14:59.999999999","18:20:00")]),empty,"no_candidate")
    tested(opening([article(1,"GOOG","18:30:03")]))
    tested(opening([article(1,"GOOG","18:30:03.000000001")]),empty,"held_news")
    tested(opening([article(1,"GOOG GOOGL")]))
    tested(opening([article(1,"GOOG GOOGL AAPL")]),empty,"no_candidate")
    tested(opening([article(1,"GOOG OTHER")]),empty,"no_candidate")
    tested(opening([article(1,"GOOG SPY")]),empty,"no_candidate")
    tested(opening([article(1,"GOOG"),article(2,"AAPL BRK.B")]),("GOOG","MSFT"))
    tested(opening([article(1,"GOOG"),article(2,"AAPL","18:14:00","18:15:00")]),("GOOG","MSFT"))
    tested(opening([article(1,"GOOG"),article(2,"AAPL","18:14:00","18:14:59.999999999")]))
    tested(opening([article(1,"GOOG")],stock=("GOOGL","AAPL")),empty,"no_candidate")
    tested(opening([article(1,"GOOG")],stock=("GOOG","GOOGL")),empty,"no_control")
    tested(opening([article(1,"AAPL"),article(2,"GOOG OTHER")]),("AAPL","MSFT"))
    old=article(5,"GOOGL","18:19:00")
    new=article(5,"AAPL","18:19:00","18:20:00")
    # Withheld old Alphabet tag still excludes its two classes from control eligibility.
    for order in permutations([old,new,new]):
        tested(opening(order),("AAPL","MSFT"))
    contested=old|{"symbols":["GOOG"]}
    for order in permutations([old,new,contested]):
        tested(opening(order),empty,"held_news")
    for bad in ({"source":"unknown"},{"source":"Benzinga"},{"id":True},{"id":0},{"symbols":[]},
                {"symbols":["GOOG","bad"]},{"symbols":["GOOG","NO\n"]},{"created_at":None},
                {"updated_at":"2026-12-30T18:14:59Z"},{"link":"do not return this"}):
        tested(opening([old|bad]),empty,"held_news")
    for bad in ({"source":"benzinga"},{"created_at":utc("18:18:59")}):
        tested(opening([old,new|bad]),empty,"held_news")
    for more in (True,None,0,"",[]):
        p=opening()
        p["news_page"]["more"]=more
        tested(p,empty,"held_news")
    tested(opening([article(i,"GOOG") for i in range(1,50)]))
    tested(opening([article(i,"GOOG") for i in range(1,51)]),empty,"held_news")
    # Original publication dominates a later revision. A recent update is not recent publication.
    p=opening([article(1,"AAPL","18:16:00","18:30:03"),article(2,"GOOG","18:19:00")])
    change(p,"AAPL",bid="99.99",ask="100.01")
    tested(p,("GOOG","MSFT"))
    # Tied original publications. Narrowest gap wins, then alphabetic order.
    p=opening([article(1,"AAPL"),article(2,"GOOG")])
    tested(p,("AAPL","MSFT"))
    change(p,"AAPL",bid="99.9499999999")
    tested(p,("GOOG","MSFT"))
    # Rational gaps, not equal display gaps. Alphabetical AAPL loses by less than 1e-6 bp.
    p=opening()
    change(p,"AAPL",bid="99.9499999999")
    tested(p,("GOOG","MSFT"))
    p=opening([article(1,"GOOG","18:29:00","18:30:03")])
    change(p,"GOOG",source_utc=utc("18:30:03"),age_ms=2000)
    tested(p)
    change(p,"GOOG",source_utc=utc("18:30:02.999999999"))
    tested(p,empty,"no_candidate")
    # Keep a failed price failed even if its raw page looks usable.
    p=opening()
    change(p,"GOOG",status="old")
    tested(p,empty,"no_candidate")
    p=opening()
    change(p,"GOOG",source_utc=utc("18:30:00"),age_ms=5000)
    tested(p)
    change(p,"GOOG",source_utc=utc("18:29:59.999999999"))
    tested(p,empty,"invalid_screen")
    for key,value in (("z","B"),("t",utc("18:30:02")),("bs",True),("as",0),("c",[]),("ap","100.051")):
        p=opening()
        p["quote_page"]["quotes"]["GOOG"][key]=value
        tested(p,empty,"invalid_screen")
    for field,value in (("open",False),("open",1),("started",utc("18:29:59.999999999")),
                        ("seen",utc("18:32:00")),("checked",utc("18:30:04")),
                        ("provider",utc("18:29:34.999999999")),("provider",utc("18:30:05.000000001")),
                        ("requested",utc("18:30:02.999999999")),("news_seen","bad")):
        tested(opening()|{field:value},empty,"invalid_clocks")
    tested(opening()|{"provider":utc("18:29:35")})
    p=opening()
    p["screen"]["open"]=False
    tested(p,empty,"invalid_clocks")
    assert verify(b'{"slot":"a1","slot":"b1"}',"a1")["state"]=="invalid_packet"
    assert verify(json.dumps(opening(slot="b1")).encode(),"a1")["state"]=="invalid_packet"
    assert verify(json.dumps(opening()|{"unavailable":"missing"}).encode(),"a1")["agrees"] is None
    for slot in ("a2","b2","c2","../a1"):
        try:verify(b"{}",slot)
        except ValueError:continue
        raise AssertionError("Unexpected slot")
    return dict(synthetic_openings=cases,changed_selection_checks=cases,packet_failures=3,
                rejected_nonopenings=4,orders=0)


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
