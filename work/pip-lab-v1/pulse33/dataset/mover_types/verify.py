"""Rebuild the classification, require the two separate reviewer results and preserve ordering."""
from pathlib import Path
from runpy import run_path
from hashlib import sha256
import json,sys

ROOT=Path(__file__).resolve().parent

def need(x):
    if not x:
        raise AssertionError("instrument replay mismatch")

def pins():
    return {x.relative_to(ROOT).as_posix():sha256(x.read_bytes()).hexdigest() for x in sorted(ROOT.rglob("*"))
            if x.is_file() and x!=ROOT/"Receipt.json" and x.suffix!=".pyc"}

def proof():
    need(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12))
    source=json.loads((ROOT/"Screen.json").read_bytes())
    c=run_path(str(ROOT/"classify.py"))
    expected=c["encode"]()
    need(expected==(ROOT/"Classified.json").read_bytes())
    rows=json.loads(expected)
    cover=run_path(str(ROOT/"coverage/verify.py"))["check"]()
    critic=run_path(str(ROOT/"critic/verify.py"))["check"]()
    all_rows=[]
    ranks={}
    counts=rows["counts"]
    need(counts==dict(ADS=2,common=5,ordinary=5,warrant=15,right=3,contingent_right=1,warrant_form=3))
    for side in ("gainers","losers"):
        panel=rows[side]
        values=panel["rows"]
        all_rows.extend(values)
        need([x["symbol"] for x in values]==source[side])
        need([x["rank_in_screen"] for x in values]==list(range(1,len(values)+1)))
        shares=[x for x in values if x["share_or_ADS_rank"] is not None]
        need([x["share_or_ADS_rank"] for x in shares]==list(range(1,7)))
        need([x["symbol"] for x in shares[:5]]==panel["including_ADS"]==
             critic[side]["first_five"]==cover[side]["including_ADS"])
        need([x["rank_in_screen"] for x in shares[:5]]==critic[side]["raw_ranks"])
        need([x["symbol"] for x in shares[5:]]==critic[side]["next"])
        need(panel["common_ordinary"]==cover[side]["common_ordinary"])
        need([x["symbol"] for x in shares if x["financial_status"]=="D"]==critic[side]["status_D"])
        need([x["symbol"] for x in values if x["financial_status"]=="D"]==cover[side]["status_D"])
        ranks[side]=panel["including_ADS"]
    need(len(all_rows)==34 and sum(x["exact_class"] for x in all_rows)==31)
    need(sum(x["financial_status"]=="D" for x in all_rows)==7)
    for row in all_rows:
        if not row["exact_class"]:
            need(row["share_or_ADS_rank"] is None and row["kind"]=="warrant_form")
            idx=[x["one_based_data_row"] for x in row["sec_associations"]][:2]
            need(idx==critic["sec_root_and_wt_rows"][row["symbol"]])
    need(len(rows["gainers"]["normal_status_subset"])==4)
    need(len(rows["losers"]["normal_status_subset"])==5)
    return dict(research_only=True,orders=0,broker_calls=0,symbols=34,exact_instrument_matches=31,
                held_vendor_aliases=3,share_or_ADS_candidates=12,independent_reviewers=2,
                top_five=ranks,screen_utc=rows["screen_utc"],pins=pins())

def encode():
    return (json.dumps(proof(),sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")

def verify():
    data=(ROOT/"Receipt.json").read_bytes()
    a=json.loads(data)
    need(a["pins"]==pins() and encode()==data)
    return {k:v for k,v in a.items() if k!="pins"}

if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
