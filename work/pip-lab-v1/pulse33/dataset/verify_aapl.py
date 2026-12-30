"""Offline audit from the original local private evidence. Never emits a market price."""
import json,sys
from datetime import datetime
from pathlib import Path
from hashlib import sha256
from runpy import run_path

HERE=Path(__file__).resolve().parent
FILES=("Plan.md","Registered.json","Historical.md","HistoryPlan.json","history.py","gate.py","verify_aapl.py",
       "aapl/Receipt.json","aapl/opening.json","aapl/Private.json",
       "coverage/First.json","coverage/History.json","coverage/Plan.md","coverage/Review.md","coverage/verify.py",
       "critic/check.py","critic/followup.py","critic/First.py","critic/Plan.md","critic/Plan2.md","critic/Review.md")


def need(ok):
    if not ok:
        raise AssertionError("private history audit mismatch")


def read(n):
    return (HERE/n).read_bytes()


def digest(x):
    return sha256(x).hexdigest()


def load(n):
    return run_path(str(HERE/n))


def controls(h):
    test=dict(s="ok",o=[12],h=[14],l=[11],c=[13],v=[7],t=[h["START"]])
    received="2026-12-30T16:54:35Z"
    parse=h["parse"]
    enc=h["enc"]
    proto=parse(enc(test),received)
    need(proto["price"]=="13" and not proto["eligible"] and proto["quote_utc"] is None)
    need(parse(enc(dict(test,symbol=["AAPL"])),received)["identity_basis"]=="response_and_path")
    count=0
    for item in (dict(s="no_data"),dict(s="error"),dict(t=[h["START"]+1]),dict(t=[True]),
                 dict(c=[False]),dict(c=["12.00"]),dict(o=[0]),dict(c=[15]),dict(c=[10]),
                 dict(v=[-1]),dict(v=[True]),dict(symbol="MSFT"),dict(symbol=["AAPL","AAPL"]),
                 dict(sale="unapproved"),dict(t=[]),dict(t=[h["START"]]*2),dict(l=[15])):
        try:
            parse(enc(dict(test,**item)),received)
        except ValueError:
            count+=1
    for data,clock in ((b'{"s":"ok","s":"ok"}',received),(b'{"s":NaN}',received),
                       (enc(test),"2026-12-29T20:59:59Z"),(b"X"*65537,received)):
        try:
            parse(data,clock)
        except ValueError:
            count+=1
    need(count==21)
    return count


def pins():
    names=(*FILES,*sorted("docs/"+x.name for x in (HERE/"docs").glob("*.json")))
    return {n:digest(read(n)) for n in names}


def proof():
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and __debug__)
    signatures=pins()
    a=load("history.py")
    clock=load("gate.py")["check"]
    reg=json.loads(read("HistoryPlan.json"))
    need(reg["supplement"]==signatures["Historical.md"]==a["PIN"])
    need(json.loads(read("Registered.json"))["plan_sha256"]==signatures["Plan.md"])
    inventory=(HERE.parents[1]/"world33/operator/Listings.json").read_bytes()
    need(digest(inventory)==reg["inventory"])
    a["identity"](json.loads(inventory))
    meta=json.loads(read("aapl/Receipt.json"))
    p=json.loads(read("aapl/Private.json"))
    need(meta["private_sha256"]==signatures["aapl/Private.json"])
    need(meta["url"]=="https://"+a["HOST"]+a["PATH"] and meta["http"]==203 and meta["calls"]==1)
    need(meta["status"]==p["mode"].replace("candle","only")=="historical_only")
    need(reg["registered_utc"]<meta["started_utc"]<=p["received_utc"]==meta["received_utc"]<=meta["finished_utc"])
    need(meta["response_sha256"]=="8ad0799f7ecd99a75a5d4a1dda9e3dc6995e85f2fc81505a875b3377cf55db0f")
    need(all(p[k]==v for k,v in a["SCOPE"].items()))
    need(p["candle_start_utc"]==a["ts"](a["START"]) and p["candle_end_utc"]==a["ts"](a["START"]+a["STEP"]))
    need(datetime.fromisoformat(p["received_utc"]).timestamp()-a["START"]-a["STEP"]==p["age_since_end_seconds"]==71675)
    need(p["quote_utc"] is None and p["eligible"] is p["current"] is p["delayed"] is False)
    need(not clock(p,"AAPL"))
    for mode,delay in (("realtime",0),("delayed",900),("delayed",1200)):
        false_record=dict(symbol="AAPL",price=p["price"],currency="USD",mode=mode,delay_seconds=delay,
                          received_utc=p["received_utc"],quote_utc=p["candle_end_utc"])
        need(not clock(false_record,"AAPL"))
    return dict(private_research=True,orders=0,anonymous_historical_bars=1,current=0,delayed=0,
                received_age_seconds=71675,synthetic_bars_rejected=controls(a),
                timing=load("critic/check.py")["challenge"](clock),
                provenance=load("critic/followup.py")["challenge"](clock),
                history_challenge=load("coverage/verify.py")["check"](),pins=signatures)


def encode():
    return (json.dumps(proof(),sort_keys=True,indent=2)+"\n").encode("ascii")


def verify():
    expected=read("HistoryReceipt.json")
    need(json.loads(expected)["pins"]==pins() and expected==encode())
    return "PASS AAPL one historical bar only. Zero current or delayed quotes."


if __name__=="__main__":
    print(verify())
