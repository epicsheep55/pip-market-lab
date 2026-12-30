"""Independent low-memory audit of the published historical screens, split and duration panels."""
import calendar
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import file_digest
import io
import json
from math import floor, isqrt
from pathlib import Path
import re
from struct import unpack_from

R = Path(__file__).resolve().parent
LAB = R.parents[1]
TEAM = R.parent
PUB = LAB.parents[1] / "outputs" / "Pip-Lab"
RUN = LAB / "run01"
DUR = TEAM / "duration"
U, H, CASH = 1_000_000, 3600, 8_000_000
TERMS = ("100_closed_each","outcomes_known","positive_both","beats_sol_both","positive_ex_best_both","positive_stress_later")


def check(x, label):
    if not x:
        raise ValueError(str(label))


def sha(p):
    with p.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def table(p):
    with p.open(encoding="utf-8",newline="") as f:
        yield from csv.DictReader(f)


def utc(t):
    return datetime.fromtimestamp(t,timezone.utc)


def stamp(t):
    return utc(t).strftime("%Y-%m-%d %H:%M")


def usd(x):
    return f"{x/U:.6f}" if x is not None else ""


def timestamp(ym):
    return int(datetime.fromisoformat(ym+"-01T00:00:00+00:00").timestamp())


def views(d,plan):
    rr = read(RUN / "receipt.json")
    check(rr["digest"] == sha(RUN/"outcomes.json")==d["receipt"],"Round 1 outcomes")
    check(rr["plan"]==sha(LAB/"protocol.json")==d["proof"],"plan")
    outcomes = read(RUN / "outcomes.json")
    audit = read(TEAM/"raceaudit/receipt.json")
    check(audit["identical_outcomes_sha256"]==d["receipt"],"raceaudit link")
    records = {}
    unknown, count, standard = 0,0,0
    for item in rr["records"]:
        arm = item["worker"]
        path = RUN / f"arm-{arm:02}.json"
        check(sha(path)==item["sha"],("source",arm))
        doc=read(path)
        check(doc["arm"]==arm and doc["plan"]==d["proof"],"worker identity")
        for group,book in doc["books"].items():
            for row in book["outcomes"]:
                key = "/".join((group,row["phase"],row["scenario"]))
                record = d["views"][key][arm-1]
                observed = {k:v for k,v in row.items() if k!="trades"}
                check(observed in outcomes,("stripped outcome",key,arm))
                t = [trade[:6]+trade[7:] for trade in row["trades"]]
                expect = dict(observed, title=plan["arms"][arm-1], hours=plan["hours"][arm-1],
                              trades=t, until=timestamp(row["end"]))
                expect["from"]=timestamp(row["start"])
                check(expect==record and row["id"]==arm,("embedded result",key,arm))
                money=peak=CASH
                dd=0
                for decision,symbol,entry,exit_ts,reason,size,pnl,end in t:
                    check(decision+H==entry<=exit_ts<record["until"] and money+pnl==end,("trade",key,arm))
                    money=end
                    peak=max(peak,end)
                    dd=max(dd,peak-end)
                check(row["n"]==len(t) and dd==row["draw"] and money-CASH==row["closed_net"],("path sums",arm,key))
                check(row["net"]==(money-CASH if row["unresolved"] is None else None),("known",arm,key))
                if row["unresolved"]:
                    unknown+=1
                    check(row["unresolved"]["unknown"]<record["until"] and row["net"] is None,"missing value")
                count+=len(t)
                if row["scenario"]=="standard": standard+=len(t)
                records[group,arm,row["phase"],row["scenario"]]=row
    check(len(records)==len(outcomes)==216 and len(d["views"])==18,"coverage")
    check((d["unknown"],d["raw"],d["closed"])==(unknown,count,standard)==(26,18269,6096),"totals")
    tests = {True:"pass",False:"fail",None:"unresolved"}
    refs={(v["group"],v["id"]):v for v in audit["filters_by_arm_and_group"]}
    used=set()
    totals=defaultdict(Counter)
    review_unknown=[]
    for line in table(PUB/"Review.csv"):
        group,arm=line["basket"],int(line["id"])
        check((group,arm) not in used,"duplicate")
        used.add((group,arm))
        v,l,s = [records[group,arm,phase,cost] for phase,cost in
                 (("validation","standard"),("later","standard"),("later","stress"))]
        def net(row,remove=False):
            if row["unresolved"]:return None
            values=[q[7] for q in row["trades"]]
            if remove and len(values)<2:return None
            return sum(values)-(max(values) if remove else 0)
        def both(remove=False,hold=False):
            states=[]
            for row in (v,l):
                x=net(row,remove)
                states.append(None if x is None else x>(row["hold_sol"] if hold else 0))
            return False if False in states else None if None in states else True
        gate=[len(v["trades"])>=100 and len(l["trades"])>=100,
              all(r["unresolved"] is None for r in (v,l,s)),both(),both(hold=True),both(remove=True),
              net(s)>0 if net(s) is not None else None]
        check(gate==d["screens"][group][arm-1],("screen",group,arm))
        ref=refs[group,arm]
        check(all(ref["criteria"][name]==(state is True) for name,state in zip(TERMS,gate)),"prior checks")
        check(not ref["passes"] and not all(gate),"held")
        expected=[group,str(arm),plan["arms"][arm-1],str(v["n"]),str(l["n"]),
                  *map(usd,(net(v),net(l),net(v,True),net(l,True),net(s))),
                  *(tests[b] for b in gate),"held","missing","missing","no"]
        check(list(line.values())==expected,("full CSV row",group,arm))
        check(tuple(line.keys())[10:16]==TERMS,"gate labels")
        if not gate[1]:review_unknown.append(f"{group}/{arm}")
        for name,state in zip(TERMS,gate):
            totals[group][name]+=int(state is True)
    check(len(used)==24 and used==set(refs),"missing gate")
    partial=0
    for row in table(PUB/"Cases.csv"):
        if row["missing_exit"]:
            check(row["net_usd"]==row["ending_usd"]=="","open case mislabel")
            partial+=bool(row["without_best_usd"])
    return dict(paths=len(records),closed=count,unknown=unknown,gate_rows=len(used),pass_by_criterion=totals,
                unknown_gate_cases=review_unknown,unresolved_cases_with_legacy_closed_only_without_best=partial)


def split(d):
    source=TEAM/"ratchet"/"levels.csv"
    check(sha(source)==sha(PUB/"Splits.csv"),"splits source")
    rows={}
    for q in table(source):
        micro=lambda k:int(Decimal(q[k])*U)
        h,g,c=micro("high"),micro("growth"),micro("locked")
        check((h,q["policy"]) not in rows,"duplicate split")
        rows[h,q["policy"]]=g
        check(c==h-g==micro("after_total_growth_loss") and micro("surplus")==0,"Core protection")
    checkpoints=[8,12,16,32,64,100,1000,10000,100000]
    check([h for h,_ in d["levels"]]==[U*k for k in checkpoints] and len(rows)==45,"checkpoints")
    for h,q in d["levels"]:
        exp={"no_split":h, "immediate":isqrt(8*U*h), "delayed":min(h,isqrt(16*U*h)),
             "marginal20":min(h,(64*U+h)//5),
             "example_fit":min(h,(400*U+17*h)//42,(800*U+h)//18)}
        check(q==exp and all(rows[h,k]==v for k,v in exp.items()),("formulas",h))
    primary=read(TEAM/"core"/"primary.json")
    frag=read(TEAM/"core"/"fragility.json")["policies"]
    for entry in d["core"]:
        match,=[q for q in primary if q["start"]==CASH and q["policy"]==entry["policy"]]
        check(all(entry[k]==match[k] for k in entry if k!="drop"),"core path")
        check(entry["drop"]==frag.get(entry["policy"],{}).get("omit_best_replayed"),"omission")
    return dict(peaks=checkpoints,allocations=len(rows),core_rows=len(d["core"]))


def windows(log,start,stop):
    daily=[]
    aligned=[]
    for t in range(start,stop,86400):
        begin=utc(t)
        y,month=divmod(begin.month+5,12)
        year=begin.year+y
        month+=1
        day=min(begin.day,calendar.monthrange(year,month)[1])
        end=int(begin.replace(year=year,month=month,day=day).timestamp())
        if end>stop:break
        total=sum(p[3] for p in log if t<=p[0]<end)
        daily.append(total)
        if begin.day==1:aligned.append(total)
    check((len(daily),len(aligned))==(550,19),"window boundaries")
    return min(daily),sum(x<0 for x in aligned),len(aligned)


def long_run(d,plan):
    publication=defaultdict(list)
    for row in table(PUB/"Long-hold.csv"):
        publication[row["universe"]+"/"+row["scenario"]].append(list(row.values()))
    src=defaultdict(list)
    for row in table(DUR/"ledgers.csv"):
        src[row["universe"]+"/"+row["scenario"]].append(list(row.values()))
    receipt=read(DUR/"receipt.json")
    check(sha(DUR/"protocol.json")==receipt["protocol"],"duration protocol")
    for file in ("results.json","ledgers.csv","rolling.csv"):
        check(sha(DUR/file)==receipt["hashes"][file],"duration source")
    results=read(DUR/"results.json")
    check(results["seal"]==receipt["protocol"],"duration seal")
    cfg=read(LAB/"inputs/majors.json")
    path=LAB/"inputs/majors.bin"
    check(sha(path)==cfg["sha"]==plan["sources"]["majors"]["bin"],"binary")
    check(sha(path.with_suffix(".json"))==plan["sources"]["majors"]["json"],"metadata hash")
    buf=path.read_bytes()
    pairs=cfg["symbols"]
    start=timestamp("2024-08")
    stop=timestamp("2026-08")
    def bar(symbol,t,idx=0):
        i=(t-cfg["start"])//H
        check(0<=i<cfg["hours"],"tape bounds")
        return unpack_from("<d",buf,(pairs.index(symbol)*cfg["hours"]+i)*56+8*idx)[0]
    stats={}
    for universe in ("all","omit_ZEC"):
        entries=[]
        last=0
        for decision in range(start,stop,6*H):
            entry=decision+H
            expiry=entry+96*H
            if decision<=last or expiry>=stop:continue
            candidates=[]
            for sym in pairs:
                if universe=="omit_ZEC" and sym=="ZECUSDT": continue
                price=bar(sym,decision-H,3)
                week=price/bar(sym,decision-168*H,3)-1
                three=price/bar(sym,decision-73*H,3)-1
                if min(week,three)>0:candidates.append((-(week+.5*three),sym))
            if not candidates:continue
            sym=min(candidates)[1]
            price=bar(sym,entry)
            hit=next((t for t in range(entry,expiry,H) if bar(sym,t,2)<=.85*price),None)
            last=hit or expiry
            ratio=bar(sym,last)/price
            if hit:ratio=min(ratio,.85)
            entries.append((decision,sym,entry,last,"stop" if hit else "time",ratio))
        for cost,bp,fee in plan["scenarios"]:
            key=universe+"/"+cost
            check(len(entries)==len(publication[key])==len(src[key]),"fills "+key)
            cash=peak=CASH
            maxdd=last_disjoint=disjoint=0
            contributions=Counter()
            positions=[]
            def pnl(size,factor):
                return floor(size*((10000-bp)/10000)**2*factor)-size-2*fee
            for n,(decision,sym,entry,exit_ts,reason,ratio) in enumerate(entries):
                size=min(620_000,(min(820_000,cash//10)-2*fee)//10000*10000)
                check(size>=420000,"tiny size")
                gain=pnl(size,ratio)
                cash+=gain
                contributions[sym]+=gain
                peak=max(peak,cash)
                maxdd=max(maxdd,peak-cash)
                if decision-168*H>last_disjoint:
                    disjoint+=1
                    last_disjoint=exit_ts
                expect=[universe,cost,stamp(decision),stamp(entry),stamp(exit_ts),sym,reason,
                        usd(size),usd(gain),usd(cash)]
                check(expect==publication[key][n],("public ledger",key,n))
                source=src[key][n]
                check(source[:8]==list(map(str,[universe,cost,decision,sym,entry,exit_ts,reason,size]))
                      and float(source[8])==round(ratio,12) and source[9:]==[str(gain),str(cash)],("source ledger",key,n))
                positions.append([exit_ts,cash,sym,gain,reason,size])
            worst,negative,aligned=windows(positions,start,stop)
            gains=sorted([p[3] for p in positions],reverse=True)
            sol=pnl(620000,bar("SOLUSDT",stop-H)/bar("SOLUSDT",start+H))
            expected=dict(positions=positions,net=cash-CASH,win=sum(g>0 for g in gains),dd=maxdd,
                          separate=disjoint,minus1=cash-CASH-gains[0],minus2=cash-CASH-sum(gains[:2]),
                          sol=sol,negative=negative,worst=worst,aligned=aligned,best=max(contributions,key=contributions.get),
                          by_asset=dict(contributions))
            for field,value in expected.items():
                check(value==d["longer"][key][field],("long data",key,field))
            r=results["rules"][universe][cost]
            check((r["ending"],r["net"],r["closed_positions"],r["winners"],r["nonoverlap_history_through_exit"],
                   r["max_drawdown"]["absolute"],r["without_best"],r["rolling_aligned"]["negative"],
                   r["rolling_aligned"]["intervals"],r["rolling_daily"]["worst"]["net"],r["asset"]["all"],
                   r["asset"]["best"],results["reference"][cost]["SOL_net"])==
                  (cash,cash-CASH,len(entries),expected["win"],disjoint,maxdd,expected["minus1"],negative,
                   aligned,worst,dict(contributions),expected["best"],sol),("duration source",key))
            stats[key]=dict(n=len(entries),net_micro=cash-CASH,ending_micro=cash,first_utc=stamp(entries[0][0]),
                            last_sale_utc=stamp(entries[-1][3]),min_size=min(r[-1] for r in positions),
                            peak_decline=maxdd,negative_aligned=negative,worst_daily=worst)
    check(set(d["longer"])==set(publication)==set(stats),"six runs")
    return stats


def main():
    manifest={name:h for h,name in map(str.split,(PUB/"SHA256SUMS").read_text("ascii").splitlines())}
    for fn,h in manifest.items():
        check(sha(PUB/fn)==h,("publication",fn))
    html=(PUB/"Lab.html").read_text("utf-8")
    raw,=re.findall(r'<script id="data" type="application/json">(.*?)</script>',html,re.S)
    d=json.loads(raw)
    del raw,html
    plan=read(LAB/"protocol.json")["data"]
    outcome=dict(files=manifest,screen=views(d,plan),split=split(d),long_hold=long_run(d,plan))
    check(sha(PUB/"Lab.html")==manifest["Lab.html"],"changed publication")
    (R/"verified.json").write_text(json.dumps(outcome,indent=2)+"\n",encoding="ascii",newline="\n")
    print(json.dumps(outcome,indent=2))


if __name__=="__main__":
    main()
