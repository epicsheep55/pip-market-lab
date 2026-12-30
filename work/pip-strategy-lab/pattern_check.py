"""Matched patterns. Local observations only. A calculator can never supply a live vote."""
from __future__ import annotations
import random,sys,time
from collections import Counter
from statistics import mean
from decimal import Decimal as D
from records import ROOT,GATES,SLOTS,VETOES,AGENTS,load,save,utc,timestamp,finite
from stream_records import fail_unless
from historic import db,market_key
from strategy import bad
from snapshot_rules import backtest
from shared_book import allocate,initial,attempt,model,History,projected_quote,old_exit,WSOL
from portfolio_study import TOKEN_2022
from hourly_study import common,prices,available
from forecast_check import checked as scorecard,origins
from cash_forecast import costs
from freeze import checksum

START=timestamp("2026-12-24T21:00:00")
END=timestamp("2026-12-25T14:00:00")
ALL=("advance","dip")
STAGES=("initial","fixed-2","fixed-3","fixed")
PORTIONS={
 "fixed-2":(START,timestamp("2026-12-25T02:00:00")),
 "fixed-3":(timestamp("2026-12-25T02:00:00"),timestamp("2026-12-25T08:00:00")),
 "fixed":(timestamp("2026-12-25T08:00:00"),END)}
SEED=19
TRIALS=10000
MIN_COUNT=20
FILES=("pattern_check.py","Pattern-check.md","test_pattern_check.py","forecast-check-frozen.json",
    "shared-frozen.json","smaller-frozen.json","forecast_check.py","hourly_study.py",
    "machine_costs.py","shared_book.py","score-initial.json","hourly-initial.json","design.json")

def registered():
    path=ROOT/"pattern-frozen.json"
    label=load(path)
    fail_unless(label["start"]==START and label["end"]==END and label["time"]<START and
       label["files"]=={k:checksum(ROOT/k)for k in FILES},"pattern definition")
    return checksum(path)

def readings(tape,t):
    fail_unless(t%300==0,"only whole bars")
    b=db.block(tape,t-1500,5,300)
    if not b:return dict(advance=None,dip=None,activity=None)
    prev,now=[D(str(x['c']))for x in b[-2:]]
    v=[D(str(x["v"]))for x in b[:-1]]
    if min(prev,now)<=0 or min(v)<0:raise ValueError("invalid candle")
    return dict(advance=prev<now<=D("1.03")*prev,dip=D(".95")*prev<=now<=D(".99")*prev,
          activity=min(v)>0 and 2*max(v)<=sum(v) and sum(v[:2])<=sum(v[2:]))

def indicator(info):
    if info["activity"]is not True:return None
    ok=[x for x in ALL if info[x]is True]
    fail_unless(len(ok)<=1,"unique direction")
    return ok[0]if ok else None

def ballot(r,trial,info,arm):
    roster=set(r["yes"])
    fail_unless(arm in ALL and len(roster)==len(r["yes"]) and roster<=set(AGENTS),"voters")
    keep=roster-SLOTS
    active=(info[arm]is True,info["activity"]is True,trial["scores"]["ownership"]is True)
    count=len(keep)+sum(active)
    pass10=count>=10 and VETOES<=keep
    selected=bool(pass10 and GATES<=keep and r["route_valid"]is True and not bad(r)
         and trial["adverse"]is False and trial["guards"]is True and all(active))
    return dict(yes=count,quorum=pass10,selected=selected)

def comparable(tape,t,h,arm):
    """Starts selected without consulting forward prices. Missing outcomes use a slot."""
    fail_unless(h in (15,60) and t%300==0 and arm in ALL,"scenario")
    n=h//5
    limit=t-1500
    lower=t-72*3600
    data={k:v for k,v in tape.items()if k>=lower and k+300<=limit}
    next_allowed=lower+1500
    groups=[]
    holes=[]
    for s in range(next_allowed,limit-h*60+1,300):
        if s<next_allowed or indicator(readings(data,s))!=arm:continue
        next_allowed=s+h*60
        bundle=db.block(data,s-300,n+1,300)
        if not bundle:
            holes.append(s)
            continue
        ratios=[tuple(b[k]/a["c"]for k in("o","h","l","c"))for a,b in zip(bundle,bundle[1:])]
        fail_unless(len(ratios)==n and all(finite(v)and v>0 for z in ratios for v in z),"prior candle")
        groups.append((s,ratios))
    return groups,holes

def path(z):
    mark=100.
    lows=[]
    event="neither"
    for _,h,l,c in z:
        hi,lo,mark=mark*h,mark*l,mark*c
        if event=="neither":
            if lo<=85:event="stop"
            elif hi>=120:event="target"
        lows.append(lo/100)
    success=event=="target"or(event=="neither"and mark>100)
    reward=1.3333 if event=="target"else -1. if event=="stop"else (mark-100)/15
    return (mark/100,tuple(lows)),event,success,reward

def draw(pool,run):
    rng=random.Random(SEED)
    tracked=Counter()
    draws=[]
    gains=0
    rewards=[]
    fail_unless(run["replays"]==TRIALS and run["window"]==0 and
       run["bars_left"]==len(pool)-1 and run["seed"]==SEED,"sample metadata")
    for _ in range(TRIALS):
        values,kind,positive,reward=path([rng.choice(slot) for slot in pool[1:]])
        draws.append(values)
        tracked[kind]+=1
        gains+=positive
        rewards.append(reward)
    for k in ("stop","target","neither"):
        fail_unless(round(tracked[k]/TRIALS,4)==run["p_"+k],"replay price mismatch")
    fail_unless(run["avg_R"]==round(sum(rewards)/TRIALS,3)and
          run["p_green"]==round(gains/TRIALS,4),"replay reward mismatch")
    return draws

def predict(tape,t,h,arm):
    history,missing=comparable(tape,t,h,arm)
    basic=dict(at=t,h=h,arm=arm,past=len(history),lost=len(missing),starts=[u for u,_ in history],
        gaps=missing,run=None,prior=None)
    if len(history)<MIN_COUNT:return basic,None,None
    pool=[[]]+[list(group)for group in zip(*(z for _,z in history))]
    sim=db.component("sim")
    r=sim.simulate(pool,100.,85.,120.,0,h//5,replays=TRIALS,seed=SEED,window=0)
    r["until"]=utc(t+60*h)[11:16]
    r["verdict"]=sim.verdict(r)
    r["notes"]=sim.verdict_notes(r)
    for k in ("hist","sample_paths","bands","band_paths"):r.pop(k,None)
    sim_paths=draw(pool,r)
    raw=[path(z)for _,z in history]
    hist=Counter(x[1]for x in raw)
    prior=dict(windows=len(raw),stop=hist["stop"],target=hist["target"],neither=hist["neither"],
               green=sum(x[2]for x in raw))
    basic.update(run=r,prior=prior)
    return basic,sim_paths,[q[0]for q in raw]

def assess(result,debit,factor,release):
    meta,draws,past=result
    if draws is None:return {}
    sim=costs(draws,debit,factor)
    real=costs(past,debit,factor)
    fail_unless(sim["eligible"]and real["eligible"]and sim["scenarios"]==TRIALS and
         real["scenarios"]==meta["past"]>=MIN_COUNT and release>0,"projection inputs")
    cautious=min(sim["one_percent"],real["one_percent"])
    return dict(conditional_mean=sim["mean"],prior_mean=real["mean"],conditional_stress=sim["one_percent"],
           prior_stress=real["one_percent"],p_positive=sim["positive"],prior_positive=real["positive"],
           allowed=cautious>0 and not meta["lost"],best_credit=release,with_returns=cautious+release)

def credit(r,sol):
    fail_unless(r["token_program"]==TOKEN_2022 and r["quote_mint"]==WSOL,"account assumptions")
    return float((model.SPL_DEPOSIT+model.EXTENSION_DEPOSIT-2*model.FEE_CAP)*D(str(sol))/model.LAMPORTS)

def historical_cash(hist,r,h,is_shared,result):
    sol=round(r["fee"]*20000,6)
    orig=initial("8.00",[],sol)
    t=r["at"]
    x=dict(method="shared"if is_shared else"original",status=None,fit=False,net=None)
    try:
        b,limit,extra,cap=allocate(orig,r,is_shared,t)
        q=projected_quote(r,limit.principal_raw,6)
        position=attempt(b,r,"8.00",q,t)
    except (ValueError,ArithmeticError) as e:
        x["status"]=str(e)
        return x
    lot=position.lot(r["mint"])
    fail_unless(limit.basis_usd==lot.basis_usd and lot.basis_usd+extra<=cap<=D(".8")
       and position.tied_lamports==model.SPL_DEPOSIT+model.EXTENSION_DEPOSIT,"account charges")
    info=dict(room=True,debit=float(lot.basis_usd),fee=float(extra+limit.exit_fee_usd),
            principal=q.principal_raw/1e6,immediate_min_usd=q.reverse_min_raw/1e6,entry_floor=limit.reverse_floor_raw/1e6)
    m=q.buy_min_raw*r["price"]/q.principal_raw
    amount=credit(r,sol)
    x.update(fit=True,total=float(extra+lot.basis_usd),principal=q.principal_raw/1e6,
         **assess(result,info,m,amount))
    settled,reason,raw,when=old_exit(hist,position,r,q,h,False)
    x["status"]=reason
    if settled is None:return x
    net=float(settled.realized_usd-orig.realized_usd)
    fail_unless(not settled.lots and settled.lamports>=2*model.FEE_CAP+model.GAS_RESERVE,"closure reserves")
    x.update(net=net,net_stress=net-raw/1e8,released=net+amount,stress_released=net+amount-raw/1e8)
    return x

def historical(data):
    history=History()
    coins,_=common()
    cache={}
    estimates=[]
    votes=[]
    rows=[]
    for old in backtest():
        m=old["mint"]
        v=history.by[m,old["cycle"]]
        fail_unless(market_key(coins[m])==market_key(v)and history.decimals[m,v["token_program"]]==6,"earlier pool")
        t=int(v["at"]//300)*300
        tape={k:q for k,q in data[m].items()if k+300<=t}
        s=readings(tape,t)
        for arm in ALL:
            b=ballot(v,old["trial"],s,arm)
            r=dict(token=v["label"],cycle=v["cycle"],utc=utc(v["at"]),mint=m,arm=arm,
                cutoff=utc(t),retained=old["trial"]["retained"],price=s[arm],activity=s["activity"],
                holder=old["trial"]["scores"]["ownership"],**b)
            votes.append(r)
            if not b["selected"]:continue
            for h in (15,60):
                tag=m,t,h,arm
                if tag not in cache:
                    cache[tag]=predict(tape,t,h,arm)
                    estimates.append(dict(mint=m,token=v["label"],**cache[tag][0]))
                prediction=cache[tag]
                for shared in (False,True):
                    rec=historical_cash(history,v,h,shared,prediction)
                    rows.append(dict(**r,minutes=h,past=prediction[0]["past"],lost=prediction[0]["lost"],**rec))
    fail_unless(len(votes)==44,"earlier coverage")
    return dict(votes=votes,costs=rows,runs=estimates)

def clock_check(data,sc):
    pool,cal=common()
    rows=[]
    runs=[]
    start=sc["start"] if sc["stage"]=="initial"else PORTIONS[sc["stage"]][0]
    finish=sc["end"]
    if sc["stage"]!="initial":
        fail_unless((start,finish)==PORTIONS[sc["stage"]],"stage cutoff")
    fail_unless(start<finish<=time.time()and finish<=END,"time period")
    existing={(v["mint"],v["stamp"]):v for v in sc["reviews"]}
    book=initial("8.00",set(pool),cal["sol"])
    for t in range(int(start),int(finish),3600):
        for m,r in sorted(pool.items()):
            tape={k:v for k,v in data.get(m,{}).items()if k+300<=t}
            f=readings(tape,t)
            arm=indicator(f)
            d=dict(at=t,token=r["label"],mint=m,arm=arm,baseline=None,net=None,net_stress=None,
                  status="signal incomplete"if None in f.values()else"no signal",**f)
            rows.append(d)
            if not arm:continue
            bundle=predict(tape,t,60,arm)
            run=bundle[0]
            runs.append(dict(mint=m,token=r["label"],**run))
            d.update(past=run["past"],lost=run["lost"])
            baseline=existing.get((m,t))
            try:
                q,info,mult=available("shared8",book,r,t,tape[t-300]["c"],cal)
            except ValueError as e:
                d["status"]="price assumptions "+str(e)
                continue
            debit=dict(info,fee=info["fee"]+info["setup"])
            change=credit(r,cal["sol"])
            d.update(**assess(bundle,debit,mult,change))
            if not baseline:
                d["status"]="no comparable hourly forecast"
                continue
            fail_unless(baseline["token"]==r["label"],"price control")
            d.update(status=baseline["reason"],baseline=baseline["expected_net"],net=baseline["net"],
                    net_stress=baseline["stress"])
            if d["net"]is not None:
                d.update(released=d["net"]+change,stress_released=d["net_stress"]+change)
    return dict(start=start,end=finish,rows=rows,runs=runs)

def stats(rows):
    triggered=[v for v in rows if v.get("arm")]
    fitted=[v for v in triggered if v.get("conditional_mean")is not None]
    paired=[v for v in fitted if v.get("net")is not None and v.get("baseline")is not None]
    positives=[v for v in fitted if v["allowed"]]
    closed=[v for v in positives if v.get("net")is not None]
    def avg(vals):
        w=list(vals)
        return mean(w)if w else None
    return dict(total=len(rows),signals=len(triggered),estimated=len(fitted),priced=len(paired),
         missed=sum(v.get("lost",0)>0 for v in fitted),
         mae=avg(abs(v["net"]-v["conditional_mean"])for v in paired),
         previous=avg(abs(v["net"]-v["baseline"])for v in paired),
         conditional=avg(v["conditional_mean"]for v in paired),realized=avg(v["net"]for v in paired),
         priced_wins=sum(v["net"]>0 for v in paired),
         eligible=len(positives),priced_eligible=len(closed),winners=sum(v["net"]>0 for v in closed),
         average=avg(v["net"]for v in closed),stress=avg(v["net_stress"]for v in closed),
         refundable=sum(v["with_returns"]>0 and not v["lost"] for v in fitted))

def summary(x):
    cases=x["runs"]
    a=[z for z in cases if z["run"]]
    return dict(conditions=len(cases),priced=len(a),paths=len(a)*TRIALS,seed=SEED)
def stage(which):
    fail_unless(which in STAGES,"unknown stage")
    if which!="initial":fail_unless(time.time()>=PORTIONS[which][1]+300,"hour not closed")
    signature=registered()
    prior=scorecard(which)
    inputs=origins(which)
    result=ROOT/("pattern-"+which+".json")
    fail_unless(not result.exists(),"completed stage exists")
    data=prices("initial")if which=="initial"else prices("future",ROOT/"fixed"/which)
    report=dict(name=which,design=signature,inputs=inputs,complete=prior["complete"])
    if which=="initial":
        report["reviews"]=historical(data)
        report["reviews"]["summary"]=summary(report["reviews"])
    report["clock"]=clock_check(data,prior)
    z=report["clock"]
    z["summary"]=summary(z)
    z["comparisons"]={arm:stats([r for r in z["rows"]if r.get("arm")==arm]) for arm in ALL}
    z["overall"]=stats(z["rows"])
    fail_unless(signature==registered()and inputs==origins(which),"inputs changed")
    save(result,report)
    if which=="initial":
        print("votes",report["reviews"]["summary"],Counter(x['arm']for x in report["reviews"]["votes"]if x["selected"]))
    print(which,z["summary"],z["overall"])

if __name__=="__main__":stage(sys.argv[1])
