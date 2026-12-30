"""Digest-pinned public sources. No imports of the renderer, classifier or technical gate."""
import hashlib
import json
import re
import runpy
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
LOCAL=Path(__file__).resolve().parent
earlier=runpy.run_path(LOCAL/"review.py")
Claims=earlier["Claims"]
require=earlier["require"]
RECEIPT="3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f"
MEMORY="95c4678fcb4af847b5260bc0bef75b761a8a0db51c3746fe9e2c7d45c58f1574"


def sealed(rel,digest):
    raw=(ROOT/rel).read_bytes()
    require(hashlib.sha256(raw).hexdigest()==digest,"Changed receipt: "+rel)
    return json.loads(raw)


def classify(c):
    n=c["candidates"]
    fresh=bool(c["complete"]>0 and c["fresh_until_ms"]>=c["now_ms"])
    if n==0:
        return "Empty"
    if c["reports"]<n:
        return "Partial" if c["reports"] else "No data"
    if not c["requested"]:
        return "Skipped"
    if c["complete"]==0:
        return "No pair"
    if not fresh:
        return "Expired"
    if c["risk_outage"] or c["workers"]!=12 or c["holds"] or c["omissions"]:
        return "Held"
    return "Pass"


def expected():
    receipt=sealed("field/dataset/Receipt.json",RECEIPT)
    require(receipt["aggregate_complete"] and not receipt["discrepancies"],"Discrepancies")
    plan=list(range(17738,17750))
    require(receipt["cycles"]==plan and receipt["before"]==plan[0]-1,"Window changed")
    def read(name):
        return sealed("operator/"+name,receipt["files"][name])
    pin=read("First.json")
    ready=read("ready.json")
    require(ready["watch_only"] is True and ready["first_observed_cycle"]==pin["cycle"]==plan[0],"First linkage")
    prev=0
    markers=[]
    total=Counter()
    reasons=Counter()
    for cycle in plan:
        data=read("screens/"+str(cycle)+".json")
        c=data["counts"]
        r=data["row_counts"]
        n=c["candidates"]
        require(data["cycle"]==cycle and prev<data["at"]<=c["now_ms"]/1000,"Clock order")
        prev=data["at"]
        if cycle==plan[0]:
            require(data["at"]==pin["published"] and all(c[k]==v for k,v in pin["counts"].items() if k!="now_ms"),"First mismatch")
        require(c["reports"]+c["omissions"]==n and c["requested"]+data["skipped"]==n,"Unreconciled candidates")
        require(data["failed"]+c["complete"]==c["requested"],"Unreconciled checks")
        require(sum(data["label_totals"].values())==n,"Unreconciled labels")
        require(r["reference"]==r["matched"]==n and r["approved"]==r["entered"]==0,"Unmatched rows or actual action")
        require(r["ballots"]==n*c["workers"],"Ballot totals")
        require((c["complete"]>0)==(c["fresh_until_ms"]>0),"Unexpected deadline")
        label=classify(c)
        require((label=="Pass")==data["technical_pass"],"Pass disagreement")
        markers.append((cycle,label))
        reasons.update(data["label_totals"])
        total.update({k:c[k] for k in ("candidates","reports","requested","omissions","complete")})
        total.update({k:data[k] for k in ("skipped","failed")})
        total.update({k:r[k] for k in ("approved","entered","ballots","reference","matched")})
        total["unmatched"]+=n-r["matched"]
        total.update(workers=int(c["workers"]==12),outage=int(c["risk_outage"]),
                     stale=int(c["complete"]>0 and c["fresh_until_ms"]<c["now_ms"]))
    for key,val in receipt["totals"].items():
        require(total[key]==val,"Independent total differs: "+key)
    require(total["skipped"]==reasons["safety"]+reasons["recency"] and total["failed"]==reasons["entry_split_refused"],"Reason sums")
    memo=sealed("operator/Memory.json",MEMORY)
    require(all(memo[k] is True for k in ("input_matches","count_claim_matches","write_claim_verified","new_writes_claim_matches")),"Replay unverified")
    overlap=memo["repeat_overlap"]
    require(not any(memo["same_timestamp"].values()),"Inherited labels present")
    require(sum(overlap.values())==memo["counts"]["timeout"]==307,"Replay sample")
    for side,bound in (("old",227),("new",5)):
        require(overlap["both"]+overlap[side+"_only"]==memo["corrected"][side+"_new_repeat"]==bound,"Replay mismatch")
    marks=Counter(x[1] for x in markers)
    metrics={"pass":f"{marks['Pass']}/12","later":f"{sum(k=='Pass' for _,k in markers[1:])}/11",
             "reports":f"{total['reports']}/{total['candidates']}","checked":f"{total['requested']}/{total['candidates']}",
             "workers":f"{total['workers']}/12","pairs":str(total["complete"])}
    for key in ("approved","entered","skipped","failed","stale","outage"):
        metrics[key]=str(total[key])
    return markers,metrics,reasons,prev,c["now_ms"],total


class Detail(Claims):
    def __init__(self):
        super().__init__()
        self.elements=[]
    def handle_starttag(self,tag,attrs):
        super().handle_starttag(tag,attrs)
        tags=set().union(*(item[2] for item in self.stack))
        if "#window" in tags and tag=="dl" and ".stats" in self.stack[-1][2]:
            self.stack[-1][2].add("@totals")
        if ".marker" in tags:
            require(not {".pass",".absence"}.intersection(tags),"Wrong marker emphasis")
        for key,val in attrs:
            if key in ("data-cycle","data-window"):
                require("#window" in tags and (key=="data-cycle")==(".marker" in tags),"Misplaced data")
                trace="@detail"+str(len(self.elements))
                self.elements.append((trace,key,val))
                self.stack[-1][2].add(trace)


def utc(ms):
    return datetime.fromtimestamp(ms//1000,timezone.utc).strftime("%H:%M:%S")+f".{ms%1000:03d} utc"


def check(html):
    earlier["check"](html)
    doc=Detail()
    doc.feed(html)
    doc.close()
    win=doc.select("#window")
    expected_slots,metrics,reasons,published,observed,total=expected()
    require("30 dec 2026" in doc.select("header"),"UTC date")
    intro=doc.select(".intro")
    require(f"across 12 scans after release, pip checked {total['requested']} of {total['candidates']} candidates." in intro and
            "no check produced both prices." in intro and "returned on their own" in intro,"Summary mismatch")
    require(win and "12 scans after release" in win and "later scans cover the remaining 11" in win,"Incomplete release period")
    require(f"pip recorded {total['ballots']} votes and no entries." in win,"Ballots or entries")
    require(f"all {total['reference']} reviews were for reference only." in win,"Reference-only context lost")
    slots=[]
    values={}
    for trace,k,v in doc.elements:
        visible=doc.select(trace)
        require(visible and visible in win,"Invisible or unplaced result")
        if k=="data-cycle":
            require(re.fullmatch(r"[0-9]{5}",v) and visible.startswith(v+" "),"Marker identity")
            slots.append((int(v),visible[len(v)+1:]))
        else:
            require(v not in values,"Duplicate result")
            values[v]=visible
    require(slots==[(cycle,label.lower()) for cycle,label in expected_slots],"Wrong slot order or state")
    require(doc.select(".marker")==" ".join(f"{cycle} {state}" for cycle,state in slots),"Unmarked slot")
    require(re.findall(r"\b\d{5}\b",win)==[str(cycle) for cycle,_ in slots],"Extra window cycle")
    require(values==metrics,"Official metrics mismatch")
    captions=dict(zip(("pass","later","reports","checked","skipped","failed","pairs","approved","entered","workers","stale","outage"),
                      ("all scans","later scans","rugcheck reports","candidates checked","skipped","failed checks","quote pairs","approved","entries","all 12 workers","expired scans","risk outages")))
    for key,label in captions.items():
        require(re.findall(r"\b"+re.escape(label)+r" (\d+(?:/\d+)?)\b",doc.select("@totals"))==[metrics[key]],"Metric label mismatch: "+label)
    require("last scan published "+utc(round(published*1000))+" and observed "+utc(observed) in win,"Last publication or observation time")
    text=doc.words().casefold()
    require("no labels carried over in this sample" in text,"Replay carry-over not reconciled")
    require(f"all {reasons['entry_split_refused']} checks ended in a split-route refusal." in win,"Refusal reason")
    require(f"pip skipped {reasons['safety']} candidates for safety and {reasons['recency']} because the recency check failed." in win,"Skip reasons")
    require("partial means one safety report was missing" in win and "skipped means no candidate reached a price check" in win
            and "no pair means a check failed to return both prices" in win,"Missing or misleading slot definitions")
    require("a pass requires every safety report, at least one current quote pair, all 12 workers and no outage or independent hold." in win
            and "a check counts one candidate, even when a local refusal stops the request." in win
            and "a scan counts as expired only when it had a complete pair and none remained current at observation." in win,"Eligibility rules")
    require(not re.search(r"\b(?:trading was approved|trades were approved|entries authorized|orders placed|worker continuity proven|same generation confirmed|no safety reports|technical success)\b",text),"Unsupported conclusion")
    return True

if __name__=="__main__":
    slots,metrics,reasons,*_=expected()
    print(slots,metrics,dict(reasons))
