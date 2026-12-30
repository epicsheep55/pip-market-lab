"""Fetch one manual, bounded batch of *past* public prices, never upcoming votes."""
from __future__ import annotations
import json,time,sys
from pathlib import Path
from records import ROOT,utc,load,save,can_lead,addr
from strategy import SPLITS,START,END
from prices import market_key,request_bars
from archives import (LABELS,audit,ready_to_sample,inputs,issues_complete,fail_unless,
                      DESIGN_END,Archive)
from price_experiment import common,FRESH

READ_LOG=ROOT/"delayed-history.jsonl"

def secondary_state():
    path=ROOT/"deferred.jsonl"
    active={}
    markets={}
    recent=0
    if path.is_file():
        with path.open("rb")as src:
            for line in src:
                if not line.endswith(b"\n"):break
                x=json.loads(line)
                if x["kind"]=="candle":
                    recent=x["saved"]
                    if x["status"]=="HTTP 429":recent+=1800
                    if x["status"] in ("HTTP 401","HTTP 403","HTTP 418","HTTP 451"):recent=END+6000
                elif x["kind"]=="receipt" and x["status"]=="eligible":
                    markets[(x['cycle'],x['mint'])]=x['row']
                    for h in (15,60):active[x["cycle"],x["mint"],h]=x["pair"]["buy"]["sent"]+h*60
                elif x["kind"]=="outcome":active.pop((x["cycle"],x["mint"],x["horizon"]),None)
    return markets,active,recent

def secondary_clear():
    _,due,recent=secondary_state()
    t=time.time()
    return t-recent>=33 and not any(-30<=t-v<=66 for v in due.values())

def groups(tag,obs):
    # Returns a closed, knowable cutoff. Never extend a study forward.
    pools,_=common()
    if tag=="fixed":
        return list(pools.values()),FRESH[1]+300,"fixed"
    if tag.startswith("fixed-"):
        n=int(tag.split('-')[1])
        if n not in (1,2,3):raise ValueError("unknown fixed stage")
        return list(pools.values()),SPLITS[n]+300,"fixed-"+str(n)
    prefix,window=tag.split("-")
    if window not in ('design','1','2','3','4'):raise ValueError("window")
    rows,end,normal=inputs(window,obs)
    if prefix=="primary":
        other,_,_=secondary_state()
        rows2=[r for r in rows if can_lead(r)or (r["cycle"],r["mint"])in other]
        return rows2,normal,window
    if prefix=="extended":
        cutoff=end+245*60
        if cutoff>END+3650:raise ValueError("No future labels")
        return [r for r in rows if can_lead(r)and r['at']+240*60>normal],cutoff,tag
    if prefix=='partial':
        # After the final block begins, prospectively close a complete
        # prefix for low-priority price diagnostics. Later entries are not filled in.
        if window!="4":raise ValueError("only the last block can be partial")
        cutoff=END+45*60
        return [r for r in rows if can_lead(r)and r['at']+240*60<cutoff],cutoff,tag
    raise ValueError('batch')

def last_status():
    if not READ_LOG.is_file():return (0,None)
    tail=READ_LOG.read_text('utf8').splitlines()
    if not tail:return (0,None)
    v=json.loads(tail[-1])
    return v['time'],v["status"]
def age_of_probe(stream):
    stamp=0
    for x in stream.trials.values():
        if x['bar_status'] not in("pacing","same close","busy","live provider limit"):
            stamp=max(stamp,x['saved'])
    return time.time()-stamp

def fetch(tag,step=1,cap=520):
    fail_unless(step in (1,5) and 0<cap<=1100,"unknown call")
    if tag.startswith('fixed')and step!=5:raise ValueError("fixed 5 minute only")
    obs=audit()
    items,cut,name=groups(tag,obs)
    fail_unless(time.time()>=cut+5,"snapshot is not due yet")
    out=(ROOT/"fixed" if name.startswith("fixed")else LABELS)/name
    if out.resolve()!=out:raise ValueError("incorrect archive")
    by={}
    for r in items:
        key=r["pair"]
        if key in by:fail_unless(market_key(r)==market_key(by[key]),"ambiguous base")
        by[key]=r
    out.mkdir(parents=True,exist_ok=True)
    priority={t['row']['pair']for t in obs.tickets.values()if t["status"]=="ok"}
    limit=time.monotonic()+cap
    clock,previous=last_status()
    if previous in ("HTTP 401","HTTP 403","HTTP 451","HTTP 418"):raise ValueError("provider unavailable")
    if previous=="HTTP 429" and time.time()-clock<1800:
        print("Provider rate cap. No requests.",flush=True)
        return
    attempts=0
    for pair,r in sorted(by.items(),key=lambda i:(i[0]not in priority,-len(i[1]["yes"]),i[0])):
        fail_unless(addr(pair),"bad pool")
        if attempts>=22:break
        target=out/(pair+"-"+str(step)+".json")
        if target.exists():continue
        while time.monotonic()<limit:
            if time.time()-clock<27 or not ready_to_sample()or not secondary_clear():
                time.sleep(1.9)
                continue
            obs=audit()
            if age_of_probe(obs)<27 or not issues_complete(obs,time.time()) or not ready_to_sample()or not secondary_clear():
                time.sleep(3)
                continue
            status,packet=request_bars(r,step,before=int(cut),count=1000,quiet_gaps=12)
            if status=="busy":
                time.sleep(1.)
                continue
            clock=time.time()
            attempts+=1
            reading=dict(time=clock,tag=tag,cutoff=cut,step=step,market=r["label"],pair=pair,status=status,
                            bars=len(packet["bars"])if packet else 0)
            with READ_LOG.open('a',encoding="utf8")as log:
                log.write(json.dumps(reading,allow_nan=False)+'\n')
            if packet is not None:save(target,packet)
            print(utc(clock),tag,step,r["label"],status,reading["bars"],flush=True)
            if status in ("HTTP 401","HTTP 403","HTTP 418","HTTP 429","HTTP 451"):return
            break
        else:break
    print("files",len(list(out.glob("*-"+str(step)+".json"))),"expected",len(by),"attempts",attempts,flush=True)
if __name__=='__main__':
    fetch(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]))
