"""Resolve this one operator-supplied sequence offline. No private connection."""
from collections import Counter
from pathlib import Path
from hashlib import sha256
from runpy import run_path
import json
ROOT=Path(__file__).resolve().parent
LAB=ROOT.parents[2]
US=LAB/"world33/dataset/first"
PINS={
    ROOT/"Screen.json":"edf94d7d76a142ebd7ddbcb308a1b52b40304b9edd62da4916da6ed1fff17452",
    US/"inputs/nasdaq.txt":"8a5f9fe98c6ec5f78ca99d127f34d9df4041474c6ab9c6704ad9129d9c315948",
    US/"inputs/sec.json":"e9e87a6f8a8a678a7072636fa0c0f67db8a77d603ccf74402ac339bbf151cf33",
    US/"rows.jsonl":"98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2",
    LAB/"world33/operator/Listings.json":"09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21"}
PAIRS={"FLYX.WS":["FLYX-WT"],"CLBR.WS":["CLBR-WT"],"NE.WS":["NE-WT","NE-WTA"]}
DIRECT={"common","ordinary"}
EQUITIES=DIRECT|{"ADS"}

def need(x):
    if not x:
        raise ValueError("US symbol check failed")

def bound(path):
    data=path.read_bytes()
    need(sha256(data).hexdigest()==PINS[path])
    return data

def index(rows):
    table={}
    for r in rows:
        if r["country"]=="US":
            k=(r["venue"],r["symbol"])
            need(k not in table)
            table[k]=r
    return table

def select(rows,kinds,only_normal=False):
    return [x["symbol"] for x in rows if x["kind"] in kinds and x["exact_class"]
            and (not only_normal or x["financial_status"]=="N")][:5]

def build():
    screen=json.loads(bound(ROOT/"Screen.json"))
    offers=index(json.loads(x) for x in bound(US/"rows.jsonl").splitlines())
    directory=index(json.loads(bound(LAB/"world33/operator/Listings.json"))["rows"])
    sec=json.loads(bound(US/"inputs/sec.json"))["data"]
    nas=bound(US/"inputs/nasdaq.txt").decode().splitlines()
    metadata=json.loads((US/"source.json").read_bytes())["components"]
    for k,f in (("sec","sec.json"),("nasdaq","nasdaq.txt")):
        need(metadata[k]["sha256"]==PINS[US/"inputs"/f] and metadata[k]["retrieved_utc"]<screen["screen_utc"])
    symbols=screen["gainers"]+screen["losers"]
    need(len(set(symbols))==len(symbols)==34)
    out=dict(research_only=True,orders=0,broker_calls=0,screen_utc=screen["screen_utc"],
             source=screen["source"],source_order_retrieved_independently=False,
             screen_sha256=PINS[ROOT/"Screen.json"],sources=metadata)
    total=Counter()
    for side in ("gainers","losers"):
        rows=[]
        eligible=0
        for pos,s in enumerate(screen[side],1):
            item=dict(rank_in_screen=pos,symbol=s)
            if s in PAIRS:
                key=s[:-3]
                need(("XNAS",s) not in offers)
                alias=[]
                for token in [key]+PAIRS[s]:
                    candidates=[(i,r) for i,r in enumerate(sec,1) if r[2:]==[token,"NYSE"]]
                    need(len(candidates)==1)
                    i,(cik,issuer,ticker,venue)=candidates[0]
                    a=offers[(venue,token)]
                    need(a["line"]==i and a["issuer_id"]==f"sec:cik:{cik:010}" and a["name"]==issuer)
                    need(directory[(venue,token)]["issuer_id"]==a["issuer_id"])
                    alias.append(dict(symbol=token,one_based_data_row=i,issuer_id=a["issuer_id"]))
                need(len(set(x["issuer_id"] for x in alias))==1)
                item.update(kind="warrant_form",exact_class=False,security_name=None,financial_status=None,
                            issuer_candidate=issuer,sec_associations=alias,
                            restriction="Exact listed series and status unresolved. No ordinary share substitution.")
            else:
                a=offers[("XNAS",s)]
                verified=directory[("XNAS",s)]
                need(all(a[k]==verified[k] for k in ("name","issuer_id","kind","symbol","venue")))
                raw=nas[a["line"]-1].split("|")
                need(raw[:2]==[s,a["name"]] and raw[3:5]==["N",a["financial_status"]] and raw[6:]==["N","N"])
                kind=a["subtype"]
                if kind=="adr":
                    need("American Depositary Shares" in a["name"])
                    kind="ADS"
                if kind=="right" and "Contingent Value Rights" in a["name"]:
                    kind="contingent_right"
                need(kind in EQUITIES|{"warrant","right","contingent_right"})
                item.update(kind=kind,exact_class=True,security_name=a["name"],financial_status=a["financial_status"],
                            nasdaq_line=a["line"],issuer_id=a["issuer_id"])
            ok=item["kind"] in EQUITIES and item["exact_class"]
            eligible+=int(ok)
            item.update(share_or_ADS_rank=eligible if ok else None)
            total[item["kind"]]+=1
            rows.append(item)
        out[side]=dict(supplied=len(rows),including_ADS=select(rows,EQUITIES),common_ordinary=select(rows,DIRECT),
                       normal_status_subset=select(rows,EQUITIES,True),rows=rows)
    out["counts"]=dict(total)
    return out

def encode():
    return (json.dumps(build(),indent=2,sort_keys=True,allow_nan=False)+"\n").encode("ascii")
