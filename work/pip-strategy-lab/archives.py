"""Delayed public outcomes and independent reconciliation. No input to voting."""
from __future__ import annotations
from collections import Counter,defaultdict
from datetime import datetime,UTC
from pathlib import Path
import json
import math
import re
import time

from stream_records import audit,fail_unless
from strategy import START,END,SPLITS,bad
from records import (ROOT,LIVE,DESIGN_END,read_range,load,save,utc,addr,can_lead,quiet,
                    GATES,SLOTS,VETOES)
from prices import market_key,request_bars,validate_bars

LABELS=ROOT/'labels'
PROOFS=ROOT/'proofs'
def proof_snapshot(begin,cutoff):
    fail_unless(START<=begin<cutoff<=END and cutoff<=time.time()-35,"wait for final ballots")
    if PROOFS.exists() and PROOFS.resolve()!=PROOFS:raise ValueError('Unexpected proof folder')
    PROOFS.mkdir(exist_ok=True)
    dest=PROOFS/(str(int(begin))+"-"+str(int(cutoff))+".json")
    if dest.exists():return load(dest)
    # Only closed journal rows, never wallet identity or social content.
    rows,errors=read_range(begin,cutoff)
    excluded={name.split(':')[0]:n for name,n in errors.items()}
    cycles=sorted({q["cycle"]for q in rows})
    proof=dict(begin=begin,end=cutoff,fetched=time.time(),rows=rows,excluded=excluded,
          first=min(cycles)if cycles else None,last=max(cycles)if cycles else None)
    save(dest,proof)
    return proof

def coverage(obs,end,live_tail=False):
    docs=sorted((load(p)for p in PROOFS.glob("*.json")),key=lambda x:x["begin"])
    frontier=START
    confirmed={}
    inadequate=Counter()
    def append(d):
        nonlocal frontier
        if d["begin"]>frontier or d['begin']<START or d['end']>end or d["end"]<=d["begin"]:return
        fail_unless(d["end"]+34<=d["fetched"],"premature receipt")
        for r in d['rows']:
            key=(r['cycle'],r["mint"])
            if key in confirmed and confirmed[key]!=r:raise ValueError('conflicting matched rows')
            confirmed[key]=r
        inadequate.update(d.get("excluded",{}))
        frontier=max(frontier,d['end'])
    for doc in docs:append(doc)
    if live_tail and frontier<end and end<=time.time()-36:
        rows,rejected=read_range(frontier,end)
        append(dict(begin=frontier,end=end,fetched=time.time(),rows=rows,excluded={s.split(':')[0]:n for s,n in rejected.items()}))
    actual={k:v for k,v in obs.rows.items()if v["at"]<frontier}
    deltas={k for k in confirmed.keys()&actual.keys()if confirmed[k]!=actual[k]}
    if deltas:raise ValueError("cycle disagrees with journal")
    cycles=sorted({k[0]for k in confirmed})
    absent=[] if not cycles else [x for x in range(cycles[0]+1,cycles[-1])if x not in obs.scans]
    observed=sorted(x['at']for x in obs.scans.values()if START<=x['at']<=frontier)
    gaps=[v-u for u,v in zip([START]+observed,observed+[frontier])if v-u>95]
    missed=set(confirmed)-set(actual)
    extra=set(actual)-set(confirmed)
    return dict(source=len(confirmed),observer=len(actual),from_utc=utc(START),to_utc=utc(frontier),end=frontier,
        approvals=sum(r['approved']for r in confirmed.values()),
        skipped=len(missed),unmatched=len(extra),absent_cycles=len(absent),long_gaps=len(gaps),
        max_gap=max(gaps,default=0),excluded=dict(inadequate),
        comparable=(frontier>=end and not inadequate and not missed and not extra and not absent and not gaps
                       and len(confirmed)>0 and not any(r['approved']for r in confirmed.values())))

def ready_to_sample():
    try:
        now=time.time()
        s=load(LIVE/'status.json')
        if not quiet(LIVE,now,14)or now-s["at"]<5.2:return False
        if re.search(r"primary limited for [1-9]",str(s.get("sources",{}).get("Trade samples",""))):
            return False
        # Yield to all qualifying scanner decisions, even after an observer issue.
        if any(VETOES<={v["agent"]for v in x["votes"]if v["vote"]=="YES"}for x in s["scans"]):
            return False
        return True
    except (KeyError,ValueError,TypeError,OSError):return False

def issues_complete(obs,now):
    # Reserve 30 seconds on either side of upcoming sale requests.
    if not obs:return False
    for key,t in obs.tickets.items():
        if t["status"]!="ok":continue
        for h in (5,15,30,60):
            if (*key,h)in obs.sales:continue
            if -32<=now-t["pair"]["buy"]["sent"]-h*60<=75:return False
    return True

def inputs(batch,obs=None):
    if batch=="design":
        return load(ROOT/'design.json'),DESIGN_END,DESIGN_END+65*60
    i=int(batch)
    if not (1<=i<=4 and obs is not None):raise ValueError('Unknown time block')
    start,end=SPLITS[i-1:i+1]
    return [q for q in obs.rows.values()if start<=q['at']<end],end,end+65*60

def capture(batch,*,step=1,cap=600):
    """One finite, delayed batch only. No recursion or scheduler."""
    if step not in (1,5)or str(batch)not in ("design","1","2","3","4"):raise ValueError('Archive parameters')
    obs=audit()
    rows,end,cuto=inputs(batch,obs)
    fail_unless(time.time()>=cuto+5,"horizon not complete")
    directory=LABELS/str(batch)
    if directory.resolve()!=directory:raise ValueError("Unexpected data path")
    directory.mkdir(exist_ok=True,parents=True)
    by={}
    for r in rows:
        if can_lead(r):
            if r["pair"]in by and market_key(r)!=market_key(by[r["pair"]]):raise ValueError("ambiguous pool")
            by[r["pair"]]=r
    cutoff=time.monotonic()+cap
    last=0
    count=0
    for pair,r in sorted(by.items(),key=lambda x:(-(len(x[1]["yes"])),x[0])):
        fail_unless(addr(pair),"invalid pool")
        dest=directory/(pair+"-"+str(step)+".json")
        if dest.exists():continue
        if count>=22:break
        while time.monotonic()<cutoff:
            if time.monotonic()-last<25 or not ready_to_sample():
                time.sleep(2.5);continue
            obs=audit()
            if not issues_complete(obs,time.time()):
                time.sleep(4);continue
            status,item=request_bars(r,step,before=int(cuto),count=1000,quiet_gaps=12)
            if status=="busy":continue
            last=time.monotonic()
            count+=1
            print(utc(time.time()),batch,r['label'],step,status,len(item["bars"])if item else 0,flush=True)
            if item is not None:save(dest,item)
            if status in ('HTTP 401','HTTP 403','HTTP 418','HTTP 429','HTTP 451'):return
            break
        else:break
    print("Markets",len(by),"files",len(list(directory.glob("*-"+str(step)+".json"))))

def packet_key(d):
    return d['mint'],d['pair'],d["quote"],d["venue"]
class Archive:
    def __init__(self,*,root=LABELS,step=1):
        self.by=defaultdict(list)
        self.step=step
        self.missing=Counter()
        self.updates=0
        self.sources=[]
        for path in sorted(root.glob("*/*-"+str(step)+".json")):
            src=load(path)
            key=packet_key(src)
            fail_unless(src["interval"]==step and path.name==src["pair"]+"-"+str(step)+".json"and all(addr(k)for k in key[:3]),"unrelated pool")
            bars=validate_bars(src["bars"],60*step)
            fail_unless(bars and max(bars)+60*step<=src["fetched_at"],"incomplete archive")
            self.sources.append(path)
            self.by[key].append((src["fetched_at"],bars))
        for arr in self.by.values():arr.sort(key=lambda z:z[0])
    def packet(self,r,deadline):
        # Earliest *single* matching snapshot after the requested endpoint.
        choices=self.by.get(market_key(r),[])
        for received,bars in choices:
            if received>=deadline:return bars
        return {}
    def path(self,r,start,end):
        units=self.step*60
        a=int(start//units)*units
        z=(int(end//units)+1)*units
        bars=self.packet(r,z)
        if not bars:return "no snapshot",[]
        if any(t not in bars for t in range(a,z,units)):return "minute gap",[]
        return "ok",[bars[t]for t in range(a,z,units)]
if __name__=="__main__":
    import sys
    capture(sys.argv[1],step=int(sys.argv[2]),cap=int(sys.argv[3]))
