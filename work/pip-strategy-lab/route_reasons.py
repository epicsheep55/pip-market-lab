"""Count a single quote status per verified review. Never persist provider text."""
from collections import Counter
from hashlib import sha256
import json
from records import ROOT,STAGED,LIVE,public_record,save,load,utc
from stream_records import audit,fail_unless as require
from freeze import checksum
from core.outcomes import _quote

HERE=ROOT/"route-history"
NAMES={"safety_skip":"Safety check","missing_sale":"Recent sale missing","deferred":"Too few possible votes",
    "other_skip":"Other reason to skip","entry_over_cap":"Entry impact above 1%",
    "preview_entry_over_cap":"Entry estimate above 1%","preview_exit_over_cap":"Exit estimate above 1%",
    "covered_over_cap":"Two prices, impact above 1%","covered_within_cap":"Both prices within 1%",
    "unsupported_route":"Unsupported route","unsupported_route_and_impact":"Unsupported and high impact",
    "unverified_route_preview":"Unverified route estimate","other_unverified":"Other unverified price",
    "covered_unknown_impact":"Impact unknown","conflicting_flags":"Conflicting evidence",
    "unknown":"Status unavailable","unmatched":"Original record unavailable"}
def key(r):
    b=json.dumps(r,sort_keys=True,allow_nan=False,separators=(",",":")).encode("utf8")
    return sha256(b).hexdigest()
def assign(observations):
    require(HERE.resolve()==HERE,"invalid archive")
    require(checksum(STAGED/"core/outcomes.py")==checksum(LIVE.parents[1]/"core/outcomes.py"),"classifier mismatch")
    HERE.mkdir(exist_ok=True)
    seen={}
    for path in HERE.glob("*.json"):
        require(path.resolve()==path and checksum(path)==path.stem,"reason checkpoint changed")
        for k,c in load(path).items():
            require(c in NAMES and c!="unmatched" and seen.setdefault(k,c)==c,"inconsistent checkpoint")
    todo={k:v for k,v in observations.items() if key(v)not in seen}
    fresh={}
    for suffix in ("",".1",".2",".3"):
        if not todo:break
        path=LIVE/("decisions"+suffix+".jsonl")
        if not path.is_file():continue
        with path.open("rb")as f:
            for line in f:
                if not line.endswith(b"\n"):break
                j=json.loads(line)
                k=(j.get("cycle"),j.get("mint"))
                if k not in todo or j.get("at")!=todo[k]["at"]:continue
                r=public_record(j)
                require(r==todo[k],"mismatched journal observation")
                c=_quote(j,j["evidence"])
                require(c in NAMES,"unrecognized quote category")
                fresh[key(r)]=c
                del todo[k]
                if not todo:break
    if fresh:
        raw=json.dumps(fresh,sort_keys=True,separators=(",",":")).encode("ascii")
        target=HERE/(sha256(raw).hexdigest()+".json")
        require(target.resolve()==target,"invalid checkpoint")
        if not target.exists():save(target,fresh)
        require(checksum(target)==target.stem,"invalid reason checkpoint")
        seen.update(fresh)
    return {k:seen.get(key(v),"unmatched")for k,v in observations.items()}
def section(rows,labels):
    q=Counter(labels[k]for k in rows)
    return dict(total=len(rows),highest=max((len(r["yes"])for r in rows.values()),default=0),
        accepted=sum(r['approved']for r in rows.values()),counts=dict(q),
        first=min((r["at"]for r in rows.values()),default=None),last=max((r["at"]for r in rows.values()),default=None))
def panel(d):
    obs=audit()
    end=d['prospective']['last']
    rows={k:r for k,r in obs.rows.items()if end and obs.scans[r["cycle"]]['at']<=end}
    require(len(rows)==d["prospective"]["stats"]["reviews"],"different snapshots")
    labels=assign(rows)
    start=d["collection"]["interruption"]["first"]
    before={k:r for k,r in rows.items()if k[0]<start}
    after={k:r for k,r in rows.items()if k[0]>=start}
    return dict(names=NAMES,before=section(before,labels),after=section(after,labels))
def markdown(d):
    from publish_findings import md_table
    b=d['routes']
    previous=b['before']
    now=b['after']
    nodes=[(label,previous['counts'].get(k,0),now['counts'].get(k,0))for k,label in NAMES.items()
        if k in previous['counts'] or k in now['counts']]
    nodes.append(("Total",previous["total"],now["total"]))
    return "\n\n".join(["## Where the route check stopped",
        "Each recorded wallet-sized review has one price status from Pip. A skipped or unsupported route can produce several NO votes on that review. The counts include rejected candidates and exclude the recording gap. They are separate from the experimental route requests.",
        md_table(["Price status","Before interruption","After restart"],nodes),
        f"After restart, {now['accepted']} of {now['total']} recorded wallet reviews had live approval. The highest vote was {now['highest']}/12." if now["total"]else "No new wallet-sized review was available after the restart.",
        "An impact estimate above the cap can stop a request before both prices exist. Two prices within the cap still require all remaining checks. Approval alone does not mean a trade was submitted or filled."])
