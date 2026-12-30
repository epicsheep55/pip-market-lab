"""Reconcile the recorded 24 December interruption without changing experiment data."""
from pathlib import Path
import json
from records import ROOT,utc
from stream_records import events,fail_unless as require

STOPPED=("reference","smaller","eight","continuity")
def gap_report(stamp):
    from resume_observation import PINS,COPY,valid,checksum
    if not COPY.is_dir():return None
    for name,(n,_) in PINS.items():
        file=name+".jsonl"
        require(valid(name,(COPY/file).read_bytes()),"interruption backup mismatch")
        with (ROOT/file).open('rb')as f:
            require(valid(name,f.read(n)),"original observation data changed")
            if name in STOPPED:require(not f.read(1),"late public observation")
    def since(name):
        with (ROOT/(name+".jsonl")).open('rb')as f:
            f.seek(PINS[name][0])
            for line in f:
                if not line.endswith(b'\n'):break
                obj=json.loads(line)
                if obj["saved"]>stamp:break
                yield obj
    current=since("forward")
    r=next(current,None)
    if r is None:return None
    prior=next(since("deferred"),None)
    a=r["gap"]
    require(prior and prior["gap"]==a and r["kind"]=="heartbeat"and prior["kind"]=="pulse"
        and a["reason"]=="interruption"and a["driver"]==checksum(ROOT/"resume_observation.py"),
        "unverified observation restart")
    baseline=list(events(COPY/"forward.jsonl"))
    prev=baseline[-1]
    require(prev["saved"]==a["previous_saved"] and prev["kind"]=="cycle" and
        prev["saved"]<a["resumed"]<=min(prior["saved"],r["saved"]),"invalid restart boundary")
    follow=next(current,None)
    first=next((v for v in current if v["kind"]=="cycle"),None)
    if first is None:return None
    require(follow and "post_gap"in follow and follow["post_gap"]["first"]==first["cycle"]
        and first["cycle"]>a["skip_through"]>=prev["cycle"]
        and first["saved"]>=a["resumed"],"invalid resumed record")
    tail=follow["post_gap"]
    return dict(previous=prev['cycle'],before=prev["saved"],resumed=a["resumed"],after=first['saved'],
        first=first["cycle"],skipped_cycles=first["cycle"]-prev["cycle"]-1,
        verified=tail["confirmed"],warnings=tail["warning_count"],reviewed=a["missed_rows"],
        approvals=a["missed_approvals"],eligible=a["missed_leaders"],stopped=list(STOPPED))

def mark(d):
    record=gap_report(d["generated"])
    if not record:return
    if d.get("completed")=="incomplete" and (ROOT/"closed-costs.json").exists():
        from records import load
        record["closed"]=load(ROOT/"closed-costs.json")["closure"]
    d["collection"]["interruption"]=record
    require(not d["prospective"]["coverage"]["comparable"],"missing coverage cannot qualify")
    for result in (d["paper"]["log"],d["experiments"]["smaller"]["summary"],d["eight"],d["continuity"]):
        require(result.get("complete") in (None,False,"incomplete"),"unexpected completed sample")
        result["complete"]="incomplete"

def section(d):
    g=d["collection"].get("interruption")
    if not g:return ""
    text=(f"**Recording gap.** The last wallet scan before the interruption was {g['previous']} at {utc(g['before'])}. "
          f"The next recorded scan was {g['first']} at {utc(g['after'])}. "
          f"The recording skipped {g['skipped_cycles']} scan numbers. "
          f"The journal contained {g['verified']} wallet-sized reviews through the restart boundary. ")
    if g['verified']==g['reviewed']:
        text+=f"{g['approvals']} had live approval and {g['eligible']} qualified for the primary quote comparison. "
    text+=("The resumed test retained warnings on "+str(g["warnings"])+
       (" token" if g['warnings']==1 else " tokens")+". It never assigned a price or trade to a missed review. "
       "The wallet-sized and deferred-quote observations resumed after the outage. "
       "The public model, smaller-order, exact $8 and recovery samples stopped early. "
       "Their earlier data remains available. A full comparison with live results is unavailable.")
    if g.get("closed"):
        text+=(" Enrollment closed at "+utc(g["closed"])+" before switching strategies. "
               "The figures below describe the original voter roster. Later market-strategy votes and real orders are excluded.")
    return text
