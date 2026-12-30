"""Summaries for the extra strategies, sensitivity calculations and hourly study."""
from __future__ import annotations
import time
from records import ROOT,utc,load,finite
from stream_records import fail_unless
from freeze import checksum
from smaller_evidence import capture,report
from public_diagnostic import trials
from snapshot_rules import ARMS,NAMES
from reserves import sensitivity
from strategy import SPLITS
from hourly_study import required,PROFILES,FUTURE,TRAIN,SEED,N
from historic import db

def clean_hourly(doc):
    grant=load(ROOT/"hourly-frozen.json")
    check=fail_unless
    check(grant["registered"]<FUTURE[0] and required()==grant["files"] and
               doc["protocol"]==checksum(ROOT/"hourly-frozen.json"),"unrecorded selection")
    start,end=doc["start"],doc["end"]
    check((doc["stage"]=="initial"and (start,end)==TRAIN)or
         (doc["stage"]!="initial"and start==FUTURE[0] and start<end<=FUTURE[1]),"forecast date")
    sim=db.component("sim")
    known=set()
    for forecast in doc["forecasts"]:
        t=forecast["stamp"]
        m=forecast["run"]
        z=forecast["prior"]
        key=t,forecast["mint"]
        check(start<=t<end and t%3600==0 and key not in known and
          m["seed"]==SEED and m["replays"]==N and m["bars_left"]==12 and forecast["hours"]>=20 and
          z["windows"]>=20 and z["target"]+z["stop"]+z["neither"]==z["windows"]
          and m["verdict"]==sim.verdict(m)and m["notes"]==sim.verdict_notes(m),"forecast changed")
        known.add(key)
    check(doc["paths"]==len(known)*N and doc["forecast_count"]==len(known)==doc["coverage"].get("ok",0),
            "forecast count")
    short={k:doc[k]for k in ("stage","paths","forecast_count","start","end","assets","markets","coverage","complete")}
    short["outcomes"]={}
    for p in PROFILES:
        short["outcomes"][p]={}
        for name in ("ranked","positive"):
            r=doc["outcomes"][p][name]
            stamps={b["at"]:b["best"]for b in r["decisions"]}
            good=[b for b in r["episodes"]if b["state"]=="priced"]
            opportunities=[x for x in stamps.values()if x is not None and x['score']>0]
            check([x["at"]for x in r["decisions"]]==list(range(int(start),int(start)+3600*r['steps'],3600))
               and r["closed"]==len(good) and r["selected"]==len(r["episodes"])and
               r["opportunities"]==len(opportunities) and r["positive"]==sum(b["net"]>0 for b in good) and
               len(r["episodes"])==(len(opportunities)if name=="positive"else sum(b is not None for b in stamps.values()))
               and (r["unresolved"]or r["steps"]==(end-start)/3600),"trade coverage")
            for m in stamps.values():
                if m is not None:check(m["score"]==min(m['simulated_stress'],m["prior_stress"]),"selection score")
            for b in r["episodes"]:
                t=b["at"]
                c=stamps[t]
                check(c["mint"]==b['mint']and c["score"]==b["score"] and (t,b["mint"])in known and
                      (name=="ranked"or c["score"]>0),"selection integrity")
            net=sum(b['net']for b in good)
            if r["unresolved"]:check(r["total"]is None and r["ending"]is None,"unknown proceeds")
            else:
                check(abs(r["beginning"]+net-r["ending"])<1e-8 and (r['total']==net if good else r['total']is None),
                       "unreconciled balance")
            path=[]
            cur=0.
            for t in good:
                cur+=t["net"]
                path.append([t["until"],cur])
            short["outcomes"][p][name]={k:v for k,v in r.items()if k not in ("episodes","decisions")}|dict(
              highest=max((b["score"]for b in stamps.values()if b),default=None),trail=path)
    return short

def stamps(now):
    def read(stage):
        f=ROOT/("hourly-"+stage+".json")
        if not f.is_file():return
        body=load(f)
        if body["end"]>now:return
        return clean_hourly(body)
    yesterday=read("initial")
    recent=None
    for name in ("fixed","fixed-3","fixed-2","fixed-1"):
        recent=read(name)
        if recent:break
    return dict(initial=yesterday,fresh=recent,period=FUTURE)

def experiments(now,archive,labels):
    sim=report(capture(now),now,archive)
    hist=trials(labels)
    return dict(hourly=stamps(now),reserves=sensitivity(),smaller=sim,history=hist,arms=ARMS)
