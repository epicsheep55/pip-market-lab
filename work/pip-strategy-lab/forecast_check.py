"""Score predeclared hourly forecasts. No network or execution capability."""
from __future__ import annotations
import json,sys,time
from statistics import mean
from collections import Counter
from records import ROOT,load,finite,utc,timestamp
from hourly_study import (TRAIN,FUTURE,prices,common,apply_trade,available,
      preset,initial,chronological_hits,sequence_data,seeded,costs,db,fail_unless)
from freeze import checksum

OPEN=timestamp("2026-12-24T19:00:00")
END=FUTURE[1]
STAGES=("initial","fixed","fixed-1","fixed-2","fixed-3")
FILES=("Forecast-check.md","forecast_check.py","test_forecast_check.py","hourly-frozen.json",
       "hourly_study.py","price_experiment.py","cash_forecast.py","machine_costs.py","hourly-initial.json")
P="shared8"

def verified():
    file=ROOT/"forecast-check-frozen.json"
    seal=load(file)
    fail_unless(seal["at"]<OPEN and seal["start"]==OPEN and seal["end"]==END and
            seal["files"]=={k:checksum(ROOT/k)for k in FILES},"forecast design")
    return checksum(file)

def outcome(bars,t,previous):
    fail_unless(finite(previous)and previous>0,"previous close")
    seq=db.block(bars,t,12,300)
    if not seq:return None
    for candle in seq:
        if candle["l"]<=previous*.85:return False
        if candle["h"]>=previous*1.20:return True
    return seq[-1]["c"]>previous

def score(values):
    if not values:return None
    fail_unless(all(type(y)is bool and finite(p)and 0<=p<=1 for p,y in values),"not probability")
    return mean((p-int(y))**2 for p,y in values)

def summarize(rows,observed,measured,prior,baseline):
    ok=[r for r in rows if r[observed]is not None]
    pairs=lambda k:[(v[k],v[observed])for v in ok]
    n=len(ok)
    model=score(pairs(measured))
    hist=score(pairs(prior))
    constant=score([(baseline,v[observed])for v in ok])
    return dict(n=n,missing=len(rows)-n,assets=len(set(v["mint"]for v in ok)),
       hours=len(set(v["stamp"]for v in ok)),hits=sum(r[observed]for r in ok),
       realized=mean(r[observed]for r in ok)if n else None,
       expected=mean(r[measured]for r in ok)if n else None,
       earlier=mean(r[prior]for r in ok)if n else None,
       calculator=model,history=hist,fixed=constant,beats_both=bool(n and model<min(hist,constant)))

def segments(rows):
    groups={}
    for label,condition in (
      ("green_50",lambda x:x["p_green"]>.5),
      ("mean_positive",lambda x:x["expected_net"]is not None and x["expected_net"]>0),
      ("all",lambda x:True)):
        subset=[x for x in rows if condition(x)]
        valid=[x for x in subset if x["positive"]is not None]
        groups[label]=dict(forecasts=len(subset),priced=len(valid),wins=sum(x["positive"]for x in valid),
             stressed=sum(x["stress"]>0 for x in valid),mean=mean(x["net"]for x in valid)if valid else None)
    return groups

def check(d,data):
    name=d["stage"]
    fail_unless(name in STAGES and d["end"]<=time.time(),"time period")
    begin=TRAIN[0]if name=="initial"else OPEN
    finish=d["end"]
    expected_start=TRAIN[0]if name=="initial"else FUTURE[0]
    fail_unless(d["start"]==expected_start and finish<=(TRAIN[1]if name=="initial"else END),
             "wrong source")
    rows=[]
    seen=set()
    pool,cal=common()
    book=initial(preset(P),set(pool),cal["sol"])
    for x in d["forecasts"]:
        t=x["stamp"]
        m=x["mint"]
        if t<begin:continue
        fail_unless(begin<=t<finish and t+3600<=finish and t%3600==0 and
            m in pool and (m,t)not in seen,"duplicate or late observation")
        seen.add((m,t))
        bars=data[m]
        past={k:z for k,z in bars.items()if k+300<=t}
        previous=x["price"]
        fail_unless(past[t-300]["c"]==previous and x["prior"]==chronological_hits(past,t,12),
              "wrong price origin")
        ratios,ordered=sequence_data(past,t,12)
        paths=seeded(ratios,12,x["run"])
        prior=x["prior"]
        fail_unless(len(paths)==10000 and len(ordered)==prior["windows"]>=20,"scoring sample")
        row=dict(mint=m,token=x["label"],stamp=t,p_green=x["run"]["p_green"],
            prior_green=prior["green"]/prior["windows"],green=None,p_gain=None,prior_gain=None,
            expected_net=None,positive=None,net=None,stress=None,reason="no outcome")
        rows.append(row)
        try:
            quote,terms,factor=available(P,book,pool[m],t,previous,cal)
        except ValueError as e:
            row.update(green=outcome(bars,t,previous),reason="reserve "+str(e))
            continue
        # Charge the extra setup once per independent first purchase, without
        # changing the token stop threshold.
        wallet=dict(terms,fee=terms["fee"]+terms["setup"])
        pred=costs(paths,wallet,factor)
        prior_ret=costs(ordered,wallet,factor)
        fail_unless(pred["eligible"]and prior_ret["eligible"],"ineligible fee estimates")
        row.update(p_gain=pred["positive"],prior_gain=prior_ret["positive"],expected_net=pred["mean"])
        row["green"]=outcome(bars,t,previous)
        if row["green"]is None:
            row["reason"]="incomplete hour"
            continue
        candidate=dict(mint=m,reference=previous,score=pred["mean"],principal=quote.principal_raw)
        settled,v,locked=apply_trade(P,book,pool[m],candidate,t,bars,cal)
        row["reason"]=v["status"]
        if locked or v["state"]!="priced":continue
        fail_unless(not settled.lots and finite(v["net"])and finite(v["stress"]),"cost outcome")
        row.update(positive=v["net"]>0,net=v["net"],stress=v["stress"])
    opportunities=int((finish-begin)//3600)*len(pool)
    fail_unless(opportunities>=len(rows),"source capacity")
    return dict(stage=name,start=begin,end=finish,complete=d["complete"],design=verified(),
        potential=opportunities,count=len(rows),gaps=opportunities-len(rows),green=summarize(
        rows,"green","p_green","prior_green",.5),cash=summarize(rows,"positive","p_gain","prior_gain",0),
        subsets=segments(rows),coverage=dict(Counter(q["reason"]for q in rows)),reviews=rows)

def origins(name):
    fail_unless(name in STAGES,"unexpected stage")
    src=ROOT/("hourly-"+name+".json")
    digest=checksum(src)
    if name=="initial":files=sorted((ROOT/"prices").glob("*-5.json"))
    else:files=sorted((ROOT/"fixed"/name).glob("*-5.json"))
    fail_unless(files,"missing price stage")
    return dict(source=digest,prices={f.name:checksum(f)for f in files})

def checked(name):
    q=load(ROOT/("score-"+name+".json"))
    fail_unless(q["stage"]==name and q["design"]==verified() and q["inputs"]==origins(name),"score provenance")
    rows=q["reviews"]
    fail_unless(q["count"]==len(rows) and q["cash"]==summarize(rows,"positive","p_gain","prior_gain",0)
         and q["green"]==summarize(rows,"green","p_green","prior_green",.5)
         and q["subsets"]==segments(rows),"recomputation")
    return q

def stage(name):
    signature=origins(name)
    dest=ROOT/("score-"+name+".json")
    fail_unless(dest.parent==ROOT and dest.resolve()==dest and not dest.exists(),"score exists")
    d=load(ROOT/("hourly-"+name+".json"))
    fail_unless(d["protocol"]==checksum(ROOT/"hourly-frozen.json"),"hourly provenance")
    mat=prices("initial")if name=="initial"else prices("future",ROOT/"fixed"/name)
    results=check(d,mat)
    fail_unless(origins(name)==signature,"inputs changed")
    with dest.open("x",encoding="utf8",newline="\n")as g:
        json.dump(dict(results,inputs=signature),g,allow_nan=False,sort_keys=True)
    x=checked(name)
    print(x["stage"],x["count"],x["green"],x["cash"],x["subsets"])

if __name__=="__main__":stage(sys.argv[1])
