"""Offline only. Replay without exposing private historical prices or contacting a provider."""
from pathlib import Path
from datetime import datetime
from hashlib import sha256
from runpy import run_path
import json,sys

ROOT=Path(__file__).resolve().parent

def need(ok):
    if not ok:
        raise AssertionError("US evidence mismatch")

def module(file):
    return run_path(str(ROOT/file))

def item(file):
    return json.loads((ROOT/file).read_bytes())

def pins():
    fixed=("HistoryReceipt.json","Owners.json","Review.md","verify.py")
    all_names=[ROOT/x for x in fixed]
    for folder in ("demo","series"):
        all_names.extend(x for x in (ROOT/folder).rglob("*") if x.is_file() and x.suffix!=".pyc")
    return {x.relative_to(ROOT).as_posix():sha256(x.read_bytes()).hexdigest() for x in sorted(all_names)}

def synthetic(r):
    parse=r["parse"]
    clock="2026-12-30T17:00:00Z"
    instant=int(datetime.fromisoformat(clock).timestamp())
    record=dict(code="AAPL.US",timestamp=instant-971,close=11)
    other=dict(record,code="MSFT.US")
    td=dict(symbol="AAPL",mic_code="XNAS",exchange="NASDAQ",currency="USD",
            timestamp=instant-9000,last_quote_at=instant-12,close="11.02",is_market_open=True)
    dump=lambda x:json.dumps(x).encode("ascii")
    def eod(pair):
        return parse("eodhd",dump(pair),clock)
    def twelve(f):
        return parse("twelve_data",dump(dict(td,**f)),clock)[0]
    rejected=0
    for pair in ([record],[other,other],[record,record],[record,other,record],
                 [dict(record,code="AAPL"),other],[dict(record,code="AAPL.CN"),other],
                 {"error":True},[record,None]):
        try:eod(pair)
        except ValueError:rejected+=1
    for raw in (b'{"symbol":"AAPL","symbol":"AAPL"}',b'{"close":NaN}',b'X'*65537):
        try:parse("twelve_data",raw,clock)
        except ValueError:rejected+=1
    need(rejected==11)
    shape=0
    for field,bad in (("currency","CAD"),("mic_code","ARCX"),("exchange","NYSE")):
        need(twelve({field:bad})["identity_ok"] is False)
        shape+=1
    for amount in (True,0,"0","-1","1e3","0.000000001",None,4.1):
        need(not twelve({"close":amount})["price_ok"])
        shape+=1
    for amount in (False,-1,0,"9",0.000000001,None):
        need(not eod([dict(record,close=amount),other])[0]["price_ok"])
        shape+=1
    need(twelve({})["price_ok"] and all(x["price_ok"] for x in eod([other,record])))
    transitions=0
    for n,label in ((-1,"future"),(0,"short_delay"),(899,"short_delay"),(900,"inside_delay_range"),
                    (1200,"inside_delay_range"),(1201,"stale"),(9000,"stale"),(9001,"outside_session")):
        row=eod([dict(record,timestamp=instant-n),other])[0]
        need(row["age_seconds"]==n and row["timing"]==label)
        transitions+=1
    for n,label in ((-1,"future"),(0,"recent_minute_label"),(120,"recent_minute_label"),(121,"stale"),
                    (9000,"stale"),(9001,"clock_order")):
        row=twelve({"last_quote_at":instant-n})
        need(row["age_seconds"]==n and row["timing"]==label)
        transitions+=1
    for missing in (None,True,str(instant),instant*1000):
        need(twelve({"last_quote_at":missing})["timing"]=="missing_clock")
        transitions+=1
    return dict(rejects=rejected,field_holds=shape,clock_checks=transitions)

def proof():
    need(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated)
    need(module("verify_aapl.py")["verify"]().startswith("PASS"))
    need(sha256((ROOT/"HistoryReceipt.json").read_bytes()).hexdigest()=="e84b2cd2228e1669b01c1e6820bfa10ac3e555de3f80a3d6474d1b317f18791c")
    roster=item("Owners.json")
    need(len(roster)==3 and {a["id"] for a in roster}=={"dataset","coverage","critic"})
    need(all(set(a)=={"file","id","task"} and (ROOT/a["file"]).is_file() for a in roster))
    demo=module("demo/reader.py")
    reg=demo["bind"]()
    rule=module("demo/coverage/isolation.py")["classify"]
    total=0
    for source,(host,path,syms) in demo["FEEDS"].items():
        start=item("demo/"+source+"/opening.json")
        done=item("demo/"+source+"/Receipt.json")
        need(start==dict(source=source,started_utc=done["started_utc"],received_utc=None,calls=1,http=None,
                         status="pending",rows=[],accepted=0,demo_only=True,symbols=list(syms),url="https://"+host+path))
        need(reg<start["started_utc"]<=done["received_utc"]<=done["finished_utc"])
        need(done["http"]==200 and done["accepted"]==0 and done["calls"]==1 and done["demo_only"] is True)
        need(done["url"]==start["url"] and done["source"]==source and [r["symbol"] for r in done["rows"]]==list(syms))
        for row in done["rows"]:
            need(row["issuer_id"]==demo["IDS"][row["symbol"]])
            age,label=demo["timing"](source,done["received_utc"],row["timestamp_utc"],row["last_quote_at_utc"])
            need((age,label)==(row["age_seconds"],row["timing"]))
            q=dict(source=source,source_mode="demo",price_utc=row["last_quote_at_utc"] or row["timestamp_utc"],
                   received_utc=done["received_utc"],confirmed_publish_time=False,delay_seconds=None,
                   real_account=False,approved_public_demo=True,symbol=row["symbol"])
            result=rule(q,as_of_utc=q["received_utc"])
            need(not result["exchange_grant"] and not result["demo_eligible"] and result["timing"]=="unverified")
            total+=1
    independent=module("demo/critic/check.py")["check"]()
    need(total==independent["receipts"]["retained_rows"]==3)
    terms=item("series/docs/official.json")
    need(terms["http"]==200 and terms["sha256"]=="63e7acd00c78723d5e679e92fca07e0a9f894444987b9c805ed7ff733da7e8f2")
    need(item("series/docs/demo-terms.json")["sha256"]==item("demo/docs/eodhd-full.json")["sha256"])
    return dict(research_only=True,orders=0,market_requests=3,historical_bars=1,anonymous_demo_rows=total,
                current_verified=0,precise_delayed_verified=0,private_series_calls=0,
                demo_delay_range_only=2,identity_holds=1,claims="diagnostics_only",controls=synthetic(demo),
                independent=independent,coverage=module("demo/coverage/verify.py")["check"](),
                boundaries=module("demo/coverage/boundary.py")["check"](),pins=pins())

def encode():
    return (json.dumps(proof(),sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")

def verify():
    fp=ROOT/"Receipt.json"
    need(pins()==item("Receipt.json")["pins"])
    need(fp.read_bytes()==encode())
    return {k:v for k,v in item("Receipt.json").items() if type(v) is not dict}

if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
