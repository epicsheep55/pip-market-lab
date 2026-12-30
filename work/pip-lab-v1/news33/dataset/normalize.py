"""Offline association and chronology only. Never imports a source transport."""
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
BOOK=HERE.parents[1]/"world33/operator/Listings.json"


def doc(obj):
    return (json.dumps(obj,ensure_ascii=True,indent=2)+"\n").encode("utf-8")


def read(path):
    return json.loads((HERE/path).read_bytes())


def require(value):
    if not value:
        raise ValueError("source_check")


def events(book):
    rows={r["symbol"]:r for r in book["rows"] if r["country"]=="US" and r["venue"]=="XNAS"}
    reg=read("Registered.json")
    require(sha256((HERE/"Plan.md").read_bytes()).hexdigest()==reg["plan_sha256"])
    require(sha256(BOOK.read_bytes()).hexdigest()==reg["listings_sha256"])
    result=[]
    for item in read("lead.json"):
        tag="log/"+item["tag"]
        receipt=read(tag+".json")
        seen=read(tag+".seen.json")
        require(receipt["sha256"]==seen["sha256"] and receipt["status"]=="received" and receipt["http"]==200)
        require(reg["utc"]<=receipt["started_utc"]<=receipt["retrieved_utc"]<=seen["seen_utc"])
        require(receipt["symbol"]==item["symbols"][0])
        clock=None
        if item["printed"].endswith(" EST"):
            local=datetime.strptime(item["printed"],"%B %d, %Y %I:%M %p EST")
            require(local.date().isoformat()==item["date"])
            clock=local.replace(tzinfo=timezone(timedelta(hours=-5))).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            require(datetime.strptime(item["printed"],"%B %d, %Y").date().isoformat()==item["date"])
        pairs=[]
        for s in item["symbols"]:
            mapped=rows[s]
            pairs.append(dict(country="US",venue="XNAS",symbol=s,instrument_id=mapped["issuer_id"]))
        result.append({k:item[k] for k in ("id","issuer","category","headline","fact","watch","source")} |
                       dict(listings=pairs,url=receipt["url"],published_date=item["date"],
                            published_utc=clock,seen_utc=seen["seen_utc"],related_date=item["period"],supersedes=None))
    primary=read("coverage/Proof.json")
    require(reg["listings_sha256"]==primary["listing_sha256"])
    proof={item["id"]:item for item in primary["evidence"]}
    for entry in read("coverage/Events.json"):
        record=proof[entry["id"]]
        require(all(record[k]==entry[k] for k in ("url","seen_utc","published_date")))
        if entry["listings"][0]["symbol"]=="AMZN":
            # Coverage's original unzoned publication tags cannot be tied to a verified UTC field.
            entry["published_utc"]=None
        result.append(entry)
    return sorted(result,key=lambda x:(-int(x["published_date"].replace("-","")),x["id"]))
