"""Private offline issuer chronology. Never fetches source content."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
NAMES=("lead.json","Plan.md","Resumed.md","Registered.json","Events.json","Review.md","Owners.json",
       "read_issuer.py","pdf_review.py","verify.py","normalize.py","critic/check.py","critic/Review.md",
       "coverage/Access.json","coverage/Scope.json","coverage/Proof.json","coverage/Clock.json","coverage/Events.json",
       "Receipt.json","critic/Final.md")
PINS={"Events.json":"f3b60e7dfa62b5e5a06dcdffd70113726a328c327c618e0e7fc827cd22cc2947",
      "coverage/Events.json":"669e935cceaa13dc00d74ba2027d939d74503487281aee9f0958b338ef20ec5b",
      "coverage/Clock.json":"486107509a3866581654cb8425dd2c8db2d9e3276e908b8515650368cc8f03b9"}


def need(value):
    if not value:
        raise ValueError("issuer_evidence")


def hashes():
    names=[*NAMES,*sorted(x.relative_to(HERE).as_posix() for x in (HERE/"log").glob("*.json"))]
    return {n:sha256((HERE/n).read_bytes()).hexdigest() for n in names}


def proof():
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and __debug__)
    pins=hashes()
    need(all(pins[n]==v for n,v in PINS.items()))
    normal=run_path(str(HERE/"normalize.py"))
    read=normal["read"]
    owners=read("Owners.json")
    need([r["id"] for r in owners]==["dataset","coverage","critic"])
    need(all(set(o)=={"id","file","task"} and o["file"] in pins and o["task"] for o in owners))
    book=json.loads(normal["BOOK"].read_bytes())
    events=normal["events"](book)
    need(normal["doc"](events)==(HERE/"Events.json").read_bytes())
    review=(HERE/"Review.md").read_text(encoding="utf-8")
    need(all(x["url"] in review for x in events))
    need(pins["Receipt.json"]=="c18e85344ddca75cbfeee43b749211d84e9aaea7a07a4c569a64f5ec637272d2")
    need(pins["critic/check.py"]=="ccc71cde9421eadabf282d0b6be39eb455d0ffb404b62a2de69c8d00fa8c9ffb")
    critic=run_path(str(HERE/"critic/check.py"))
    independent=critic["check"](events,book)
    lead=read("lead.json")
    logs={tag:(read("log/"+tag+".json"),read("log/"+tag+".seen.json")) for tag in (r["tag"] for r in lead)}
    independent["evidence"]=critic["check_receipts"](events,lead,logs,read("coverage/Proof.json"),read("coverage/Clock.json"))
    need(independent["evidence"]==dict(distinct_receipt_digests=9,explicit_est=2,date_only=7))
    need(independent["synthetic"]["rejected"]==49)
    need((independent["documents"],independent["issuers"],independent["listing_links"],
          independent["unique_listings"],independent["dual_alphabet_documents"])==(9,6,10,7,1))
    need(independent["published_in_december"]==5 and independent["exact_publication_utc"]==2)
    need(not independent["missing_selected_symbols"])
    need(read("log/googl-news.json")["http"]==200 and read("log/googl-pdf.json")["url"].startswith(
        "https://s206.q4cdn.com/479360582/files/doc_financials/2026/q3/"))
    clocks={z["id"]:z for z in read("coverage/Clock.json")["observations"]}
    dates={}
    for event in events:
        sym=event["listings"][0]["symbol"]
        if sym=="AMZN":
            item=clocks[event["id"]]
            need(item["article:published_time"][:10]==event["published_date"])
            need(event["published_utc"] is item["independently_confirmed_published_utc"] is None)
        need((sym=="AMD")==bool(event["published_utc"]))
        dates[event["id"]]=(date.fromisoformat(event["seen_utc"][:10])-date.fromisoformat(event["published_date"])).days
    need(min(dates.values())==14 and max(dates.values())==63)
    return dict(scope="US selected issuer news",external_replay=False,complete_bodies_retained=False,
                sha256=pins,independent=independent,observed_age_days=dates)


def encode():
    return (json.dumps(proof(),sort_keys=True,indent=2)+"\n").encode("ascii")


if __name__=="__main__":
    saved=(HERE/"FinalReceipt.json").read_bytes()
    need(hashes()==json.loads(saved)["sha256"])
    need(encode()==saved)
    print("PASS  9 issuer documents, 6 issuers, 7 listings, 2 explicit publication clocks")
