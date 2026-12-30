"""Redacted collection status and coverage. Includes no keys, identities or incoming messages."""
from __future__ import annotations
from collections import Counter
from stream_records import events
from records import utc,ROOT,finite
from publish_findings import md_table
import re

SOURCES={"forward":"Wallet-sized","reference":"Public model","smaller":"Smaller orders","deferred":"Deferred quotes","eight":"Exact $8","continuity":"Recovery sample"}

def clean(value):
    if isinstance(value,str)and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 /_.-]{0,45}",value):
        return value
    return "Unclassified"
def summarize_log(name,path,t):
    readings=0
    verified=0
    last=None
    last_reliable=None
    received=None
    recent=None
    errors=[]
    unmatched=[]
    extra=Counter()
    skipped=Counter()
    for x in events(path):
        if x["saved"]>t:continue
        if received is None:received=x["saved"]
        recent=x["saved"]
        if x['kind']=="error":
            errors.append(dict(source=name,time=utc(x["saved"]),type=clean(x.get("status")),
                previous=last,following=None))
            unmatched.append(errors[-1])
        if x['kind']=="cycle":
            for a in unmatched:a["following"]=x["cycle"]
            unmatched=[]
            readings+=1
            last=x["cycle"]
            group=x.get("rows",x.get("screen",{}))
            if group:last_reliable=x["at"]
            verified+=len(group)
        if x["kind"]=="candle":extra[clean(x.get("status"))]+=1
        if x["kind"]=="skip":skipped[clean(x.get("status"))]+=1
    return dict(name=name,first=received,latest=recent,cycles=readings,reviews=verified,
                last_review=last_reliable,errors=errors,candles=dict(extra),skips=dict(skipped))

def readings(d):
    stamp=d["generated"]
    out={}
    for k,name in SOURCES.items():
        path=ROOT/(k+".jsonl")
        if path.is_file():out[k]=summarize_log(name,path,stamp)
    data=ROOT/"delayed-history.jsonl"
    delayed=[]
    if data.is_file():
        for x in events(data):
            if x['time']>stamp:continue
            delayed.append(dict(at=utc(x['time']),group=clean(x["tag"]),minutes=x['step'],
               market=clean(x["market"]),status=clean(x["status"]),observations=x['bars'],cutoff=utc(x["cutoff"])))
    return dict(by=out,delayed=delayed)

def detail(d):
    ledger=d["collection"]
    n=[z for rec in ledger["by"].values()for z in rec["errors"]]
    if not n:return "There are no recorded collection errors in these logs."
    good=sum(r["previous"]is not None and r["following"]==r["previous"]+1 for r in n)
    sentence=("The collector logged one error."if len(n)==1 else f"The collectors logged {len(n)} errors.")
    response=(" The next scan number followed without a gap."if len(n)==good==1 else
              " No consecutive scan has yet been verified for that error."if len(n)==1 else
              f" Consecutive scan numbers followed {good} of the errors.")
    return sentence+response+" This does not verify every price request. See the [coverage record](Collection.md)."

def chart(d):
    ledger=d["collection"]
    o=d["prospective"]["coverage"]
    src=d["supplementary"]["deferred"]
    notes=["# Observation coverage",
       "All times on this page are UTC. Collector time is the time of a saved observation, not the execution of a trade.",
       "## Wallet-sized control",
       f"Through {utc(o['end'])} the source journal contained {o.get('source',0)} eligible wallet-sized reviews and the collector recorded {o.get('observer',0)}. The comparison found {o.get('skipped',0)} skipped and {o.get('unmatched',0)} unmatched records. {sum(o.get('excluded',{}).values())} reference or otherwise excluded reviews fall outside that comparison. Missing and excluded periods prevent a full-interval claim.",
       "The model using reference-market information cannot stand in for the wallet. An earlier agreement between a subset of records and the source does not prove that the wallet stayed connected.",
       "## What each recorder received"]
    from restart_note import section
    interrupted=section(d)
    if interrupted:notes.insert(2,interrupted)
    def stamp(x):return utc(x)if x else "—"
    rows=[[r["name"],stamp(r["first"]),stamp(r["latest"]),r["reviews"]if k!="deferred"else src.get("examined",0),
           stamp(r["last_review"]),len(r["errors"])] for k,r in ledger['by'].items()]
    notes.append(md_table(["Recorder","First event","Latest event","Reviews or checks","Last review","Errors"],rows))
    notes.append("The deferred check emits periodic summaries. The other collectors can observe a scan with no eligible reviews. Recorded times need not advance together. Separate samples can observe some of the same reviews.")
    errors=[e for q in ledger["by"].values()for e in q["errors"]]
    if errors:
        notes.append("## Read and collection errors")
        notes.append(md_table(["Recorder","Time","Type","Prior scan","Next scan"],
          [[v["source"],v["time"],v["type"],v['previous']if v['previous']is not None else "—",
           v['following']if v['following']is not None else "—"]for v in errors]))
        if ledger["by"].get("eight",{}).get("errors"):
            notes.append("The exact $8 test requires a fully clean recording for a confirmed comparison. Any recorder error in that test prevents a confirmed result, even when later checks find adjacent scan numbers. Its separate price observations can still be inspected.")
        notes.append("An access error means an attempted operation failed. The records do not establish the underlying cause. These numbers show whether the collector later saved a new observation. Failed data is never turned into a YES.")
    import route_reasons
    notes.append(route_reasons.markdown(d))
    notes.append("## Requests during scanning")
    counts=[[v["name"],kind,word,n]for v in ledger["by"].values()for kind in ("candles","skips")for word,n in v[kind].items()]
    if counts:notes.append(md_table(["Recorder","Check","Result","Count"],counts))
    else:notes.append("No matching request events.")
    notes.append("## Delayed history")
    notes.append("Later price downloads are outcome labels or inputs for retrospective simulations. They cannot change an original vote. A provider rate limit is recorded even if a later request succeeds.")
    if ledger["delayed"]:
        notes.append(md_table(["Received","Group","Market","Minutes","Result","Bars"],
            [[r["at"],r["group"],r["market"],r["minutes"],r["status"],r["observations"]]for r in ledger["delayed"]]))
    else:notes.append("No delayed price requests.")
    return "\n\n".join(notes)+"\n"
