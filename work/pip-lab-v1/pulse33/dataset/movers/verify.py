"""No network, credentials, broker, quoted prices or disk writes."""
from pathlib import Path
from datetime import date,datetime
from fractions import Fraction
from hashlib import sha256
from runpy import run_path
from email.utils import parsedate_to_datetime
import sys,json

ROOT=Path(__file__).resolve().parent

def need(x):
    if not x:
        raise AssertionError("notice audit mismatch")

def load(x):
    return json.loads((ROOT/x).read_bytes())

def pins():
    return {x.relative_to(ROOT).as_posix():sha256(x.read_bytes()).hexdigest() for x in sorted(ROOT.rglob("*"))
            if x.is_file() and x!=ROOT/"Receipt.json" and x.suffix!=".pyc"}

def change(last,reference,old,new,basis):
    if not all(type(v) is int and v>0 for v in (last,reference,old,new)):
        return None
    if basis=="raw":
        denom=Fraction(reference*old,new)
    elif basis=="already_adjusted":
        denom=Fraction(reference)
    else:
        return None
    return 100*(last/denom-1)

def check():
    need(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site)
    sig=pins()
    need(sig["Notices.json"]=="d747aa2d6d22e6bf928d20475d74385bdd9dcb33f92d4f8234312df12ed59396")
    data=load("Notices.json")
    book=(ROOT.parents[2]/"world33/operator/Listings.json").read_bytes()
    need(sha256(book).hexdigest()==data["listing_directory_sha256"])
    for symbol,proof in data["inventory"].items():
        subset=[r for r in json.loads(book)["rows"] if (r["symbol"],r["country"])==(symbol,"US")]
        need(len(subset)==1 and all(subset[0][k]==v for k,v in proof.items()) and subset[0]["kind"]=="common")
    for f,k in (("halts","feed"),("trading-codes","definition"),("all-headlines","news_feed")):
        ref=load("docs/"+f+".json")
        row=data[k]
        need(ref["url"]==row["source"] and ref["http"]==200 and ref["observed_utc"]==row["observed_utc"])
        if "published_utc" in row:
            need(data["operator_reference_utc"]<row["published_utc"]<=row["observed_utc"])
    need(data["feed"]["response_sha256"]==load("docs/halts.json")["sha256"])
    need(data["definition"]["code"]==data["record"]["reason"]=="M1")
    need(data["record"]["actual_trade_resumption"] is data["record"]["actual_quote_resumption"] is None)
    v=load("coverage/vrax/Event.json")
    c=load("critic/cycu/Receipt.json")
    need(parsedate_to_datetime(v["rss_pubDate"])==datetime.fromisoformat(v["published_utc"]))
    need(v["published_utc"]<data["operator_reference_utc"]<v["read_utc"])
    need(v["issuer"]==data["record"]["issuer"] and v["symbol"]=="VRAX" and v["expected_ticker"]=="VRAX")
    need(v["consolidation_expected_at_open"]==data["record"]["scheduled_resumption_date"]=="2026-12-30")
    need((v["old_shares"],v["new_shares"])==(4,1) and v["suspension_stayed_pending_hearing"])
    need(not v["corporate_action_execution_confirmed"] and not v["final_listing_status_confirmed"])
    need(c["symbol"]==c["release"]["symbol_after"]=="CYCU" and not c["same_day_cause_verified"])
    need((c["release"]["before_shares"],c["release"]["after_shares"])==(8,1))
    gap=(date.fromisoformat(v["consolidation_expected_at_open"])-date.fromisoformat(c["release"]["effective"])).days
    need(gap==124)
    need(change(4,1,4,1,"raw")==change(4,4,4,1,"already_adjusted")==0)
    need(change(4,1,4,1,None) is None and change(4,1,False,1,"raw") is None)
    need(change(4,1,1,1,"raw")==300)
    feeds=load("critic/Sources.json")
    need((len(feeds),sum(a.get("http")==200 for a in feeds),sum(a.get("total",0) for a in feeds),
          sum(a.get("target",0) for a in feeds))==(16,8,205,29))
    proof=run_path(str(ROOT/"coverage/verify.py"))["check"]()
    need(proof["synthetic_complete"]==3 and proof["synthetic_rejected"]==54)
    return dict(research_only=True,prices_collected=0,ranks_verified=0,broker_calls=0,orders=0,
                vrax_adjustment_basis_required=True,cycu_previous_split_days=gap,
                actual_resumption_established=False,independent_controls=proof,pins=sig)

def encode():
    return (json.dumps(check(),indent=2,sort_keys=True,allow_nan=False)+"\n").encode("ascii")

def verify():
    stored=(ROOT/"Receipt.json").read_bytes()
    doc=json.loads(stored)
    need(doc["pins"]==pins() and encode()==stored)
    return {k:v for k,v in doc.items() if type(v) is not dict}

if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
