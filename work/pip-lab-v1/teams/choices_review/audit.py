"""Offline cross-check of the monthly decision release. Uses no production modules."""
from pathlib import Path
from hashlib import sha256,file_digest
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import json,csv,zipfile,math,re,struct,sys
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
RUN=ROOT/"round2b"/"r01"
PUB=ROOT.parents[1]/"outputs"/"Pip-Choices"
PIN="43866ce85bb9587d485384641bef3f5f3f32ad2a9f1edf03635f273196c5bcfc"
START=8_000_000
HOUR=3600
def ok(test,*msg):
    if not test:raise ValueError(msg)
def sha(path):
    with path.open("rb") as f:return file_digest(f,"sha256").hexdigest()
def doc(path):return json.loads(path.read_bytes())
def canonical(obj):return (json.dumps(obj,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")
def digest(obj):return sha256(canonical(obj)).hexdigest()
def readcsv(name):
    with (PUB/name).open(encoding="utf8",newline="") as f:yield from csv.DictReader(f)
def txt(x):return "" if x is None else str(x)
def usd(x):return "" if x is None else f"{x/1e6:.6f}"
def ts(month):return int(datetime.fromisoformat(month+"-01T00:00:00+00:00").timestamp())
def utc(sec):return datetime.fromtimestamp(sec,timezone.utc).strftime("%Y-%m-%d %H:%M")
def shift(ym,by):
    y,m=map(int,ym.split("-"))
    year,mi=divmod(y*12+m-1+by,12)
    return f"{year:04d}-{mi+1:02d}"
def allsum(vals):
    vals=list(vals)
    return sum(vals) if None not in vals else None

def release():
    global PUB
    live=sha(PUB/"SHA256SUMS")==PIN
    if not live:PUB=ROOT/"desk2"/"review-43866ce8"
    ok(sha(PUB/"SHA256SUMS")==PIN,"release identity")
    pub={n:h for h,n in map(str.split,(PUB/"SHA256SUMS").read_text("ascii").splitlines())}
    ok(len(pub)==12 and all(sha(PUB/n)==h for n,h in pub.items()),"publication")
    with zipfile.ZipFile(PUB/"Replay.zip") as z:
        index={n:h for h,n in map(str.split,z.read("SHA256SUMS").decode("ascii").splitlines())}
        ok(len(z.namelist())==len(index)+1 and set(z.namelist())==set(index)|{"SHA256SUMS"},"replay inventory")
        for n,h in index.items():
            with z.open(n) as f:ok(file_digest(f,"sha256").hexdigest()==h,"archive hash",n)
            target=ROOT/n
            if n in ("README.md","verify.py"):target=ROOT/"desk2"/("Replay.md" if n=="README.md" else n)
            ok(target.resolve().is_relative_to(ROOT) and sha(target)==h,"zip vs local",n)
    p=doc(PUB/"Process.json")
    r=doc(RUN/"receipt.json")
    spec=doc(RUN.parent/"Protocol.json")["design"]
    ok(p["receipt"]==sha(RUN/"receipt.json") and p["output"]==r["output"]==sha(RUN/"results.json"),"receipt")
    ok(p["corrected"]==r["protocol"]==sha(RUN.parent/"Protocol.json"),"protocol")
    ok(sha(ROOT/"protocol.json")==spec["parent"],"ancestor")
    ok(sha(RUN.parent/"Plan.md")==sha(PUB/"Methods.md"),"methods")
    ok(all(sha(RUN.parent/name)==h for name,h in spec["check"].items()),"source seal")
    ok(len({w["pid"] for w in r["workers"]})==12==p["actual_processes"]==r["overlap"],"workers")
    ok(0<p["common_ns"]==min(w["end"] for w in r["workers"])-max(w["begin"] for w in r["workers"]),"overlap")
    for w in r["workers"]:
        ok(w["launcher"] in (w["parent"],w["pid"]) and r["started"]<=w["begin"]<w["end"]<=r["ended"],"window")
        ok(sha(RUN/f"arm-{w['worker']:02d}.json")==w["sha"],"worker sha")
    matches=p["rehearsal_results_matched"]
    ok(len(matches)==11,"partial count")
    for name,h in matches.items():
        old=doc(ROOT/"round2"/"r01"/name);new=doc(RUN/name)
        ok(old.pop("policy")==sha(ROOT/"round2"/"Protocol.json") and new.pop("policy")==r["protocol"],"retry")
        ok(old==new and digest(old)==h,"partial match")
    return dict(manifest=PIN,live_at_start=live,published=pub,replay_members=len(index),round2b_anchors={
        k:p[k] for k in ("corrected","receipt","output","actual_processes","common_ns")},partial_repeat_matches=len(matches))


def votes(row,major,breadth,mood):
    hour,six,day,three,week,breakout,volume,buy,noise,rsi,dist,z,ma,prior,dollars=row
    trend=day>0 and six>0
    dip=z<-1.75 and rsi<.40
    return (day if trend else None,
            -six if week>0 and six<-.015 and hour>0 else None,
            breakout if breakout>0 and volume>1.25 else None,
            buy if buy>.54 and volume>=1.2 and six>0 else None,
            week if major and week>0 and day>=0 else None,
            volume if volume>=2 and .005<six<.10 else None,
            ma if .5<rsi<.8 and ma>0>=prior else None,
            -day if mood is not None and mood<=35 and hour>0 and day<0 else None,
            -z if z<=-1.75 and rsi<.4 else None,
            week+.5*three if week>0 and three>0 else None,
            day if breadth>=.6 and trend else -z if breadth<=.4 and dip else None,
            breakout/(.0001+noise) if noise<.004 and volume>1.5 and breakout>0 and buy>.5 else None)

class Market:
    def __init__(self,g,spec):
        self.g=g
        self.arms=list(range(1,14 if g=="majors" else 13))
        self.first,self.count=("2025-02",18) if g=="majors" else ("2025-07",17)
        self.months=[shift(self.first,n) for n in range(-6,self.count)]
        self.eval=self.months[6:]
        self.hold=spec["hours"]+[96]
        for ext,h in spec["sources"][g].items():
            ok(sha(ROOT/"inputs"/f"{g}.{ext}")==h,"R1 input")
        cfg=doc(ROOT/"inputs"/(g+".json"))
        self.base=cfg["start"];self.n=cfg["hours"];self.syms=cfg["symbols"]
        self.buf=(ROOT/"inputs"/(g+".bin")).read_bytes()
        self.picks={i:[] for i in self.arms}
        with (ROOT/"inputs"/(g+".jsonl")).open("rb") as f:
            for pos,line in enumerate(f):
                i,mood,feats=json.loads(line)
                ok(i==168+6*pos,"source stride")
                ready=[j for j,v in enumerate(feats) if v is not None]
                scores={a:[] for a in self.arms}
                if len(ready)>=4:
                    breadth=sum(feats[j][2]>0 for j in ready)/len(ready)
                    for j in ready:
                        major=self.syms[j][:-4] in ("BTC","ETH","BNB","SOL")
                        ratings=votes(feats[j],major,breadth,mood)
                        for arm,score in enumerate(ratings,1):
                            if score is not None:scores[arm].append((-score,j))
                        if g=="majors" and self.syms[j]!="ZECUSDT" and len([k for k in ready if self.syms[k]!="ZECUSDT"])>=4 and ratings[9] is not None:
                            scores[13].append((-ratings[9],j))
                for a in self.arms:self.picks[a].append([i,min(scores[a])[1] if scores[a] else None])
        self.history={}
        for arm in self.arms:
            obj=doc(RUN/f"arm-{10 if arm==13 else arm:02}.json")["baskets"][g]
            rec,=[v for v in obj if v["id"]==arm]
            ok(rec["picks"]==self.picks[arm],"signal disagreement",g,arm)
            self.history[arm]={q["start"]:q for q in rec["history"]}
            ok(list(self.history[arm])==self.months,"rehearsal dates")
    def price(self,j,i,k=0):
        ok(0<=i<self.n,"bar bounds")
        return struct.unpack_from("<d",self.buf,(j*self.n+i)*56+8*k)[0]
    def idx(self,m):return (ts(m)-self.base)//HOUR
    def sol(self,start,end,bp,fee):
        j=next(j for j,s in enumerate(self.syms)if s.startswith("SOLUS"))
        return pnl(620000,self.price(j,self.idx(end)-1)/self.price(j,self.idx(start)+1),bp,fee)


def pnl(stake,ratio,bp,fee):
    return math.floor(stake*((10000-bp)/10000)**2*ratio)-stake-2*fee

def locked(h,split):
    if split=="no_split":return 0
    if split=="immediate":return h-math.isqrt(8_000_000*h)
    if h<=16_000_000:return 0
    if split=="delayed":return h-math.isqrt(16_000_000*h)
    if split=="marginal20":return h-(h+64_000_000)//5
    return h-min((400_000_000+17*h)//42,(800_000_000+h)//18)

def run(mkt,months,case,split="no_split",practice=False,slippage=1.):
    scenario,bp,fee=case
    cash=peak=START
    last_busy=core=dd=0
    gap=None
    trades,logs,reports=[],[],[]
    totals=Counter()
    for month,arm in months:
        first,end=mkt.idx(month),mkt.idx(shift(month,1))
        opening,pre=cash,len(trades)
        counts=Counter()
        if arm is None:counts["cash_month"]=1
        else:
            horizon=mkt.hold[arm-1]
            for i in range(first,end,6):
                t,j=mkt.picks[arm][(i-168)//6]
                ok(t==i,"grid")
                if practice:counts["reviews"]+=1
                if j is None:continue
                counts["signals"]+=1
                if i<=last_busy:
                    counts["overlap"]+=1
                    continue
                start=i+1
                expire=start+horizon
                if expire>=end:
                    counts["window_end" if practice else "month_end"]+=1
                    continue
                stake=min(620000,((min(820000,(cash-core)//10)-2*fee)//10000)*10000)
                if stake<420000:
                    counts["too_small"]+=1
                    continue
                opening_price=mkt.price(j,start)
                if opening_price<=0:
                    counts["no_entry"]+=1
                    continue
                sym=mkt.syms[j]
                if arm==13:ok(sym!="ZECUSDT","ZEC admitted")
                decision=mkt.base+i*HOUR
                for k in range(start,expire+1):
                    sell=mkt.price(j,k)
                    ratio=sell/opening_price
                    if sell<=0:
                        why="unpriced"
                        break
                    if k==expire:
                        why="time"
                        break
                    if mkt.price(j,k,2)<=.85*opening_price:
                        ratio=min(.85,ratio)
                        why="stop"
                        break
                counts[why]+=1
                exit_time=mkt.base+k*HOUR
                if why=="unpriced":
                    gap=dict(month=month,symbol=sym,entry=decision+HOUR,ticket=stake,unknown=exit_time)
                    break
                last_busy=k
                change=pnl(stake,ratio*slippage,bp,fee)
                expense=pnl(stake,ratio*slippage,0,0)-change
                cash+=change
                peak=max(cash,peak);dd=max(dd,peak-cash)
                new=locked(peak,split)
                ok(core<=new<=cash and new-core<=max(change,0),"reserve breach")
                core=new
                trades.append([decision,sym,decision+HOUR,exit_time,why,arm,stake,change,cash,core,expense])
                if practice:logs.append([decision,sym,decision+HOUR,exit_time,why,stake,round(ratio,12),change,cash])
        totals.update(counts)
        reports.append(dict(month=month,arm=arm,net=cash-opening if not gap else None,
                            closes=len(trades)-pre,settled=cash,held=core,audit=dict(counts)))
        if gap:break
    profits=[q[7] for q in trades]
    realized=cash-START
    net=realized if gap is None else None
    if practice:
        missing=None
        if gap is not None:missing=dict(decision=gap["entry"]-HOUR,entry=gap["entry"],unknown=gap["unknown"],
                                         size=gap["ticket"],asset=gap["symbol"])
        return dict(n=len(trades),net=net,closed_net=realized,draw=dd,wins=sum(n>0 for n in profits),
                    hold_sol=mkt.sol(month,shift(month,1),bp,fee),best=max([0]+profits),
                    unresolved=missing,audit=dict(totals),hash=digest(logs))
    return dict(division=split,scenario=scenario,net=net,closed_net=realized,closes=len(trades),
                winners=sum(n>0 for n in profits),month_count=sum(q["net"] is not None for q in reports),
                skip=totals["cash_month"],active=sum(q["closes"]>0 for q in reports),
                cost=sum(q[-1] for q in trades),settled_high=peak,locked=core,draw=dd,
                without_trade=net-max([0]+profits) if net is not None else None,
                without_month=net-max([0]+[q["net"] for q in reports]) if net is not None else None,
                first_gap=gap,events=dict(totals),reports=reports,trades=trades)


def training(mkt,cases,exports):
    for arm in mkt.arms:
        for month in mkt.months:
            expected=mkt.history[arm][month]
            ok(expected["end"]==shift(month,1),"month end")
            for case in cases:
                r=run(mkt,[(month,arm)],case,practice=True)
                stored=expected["values"][case[0]]
                ok(r==stored,"rehearsal",arm,month,case,{k:(r[k],stored[k]) for k in r if r[k]!=stored[k]})
                exports["Rehearsals"].append([mkt.g,arm,month,case[0],r["n"],usd(r["net"]),usd(r["hold_sol"]),usd(r["best"]),r["hash"]])


def plan_months(mkt,exports):
    output=[]
    last=None
    for month in mkt.eval:
        when=[shift(month,j) for j in range(-6,0)]
        rank={}
        for arm in range(1,13):
            items=[mkt.history[arm][m]["values"] for m in when]
            a=[q["standard"] for q in items]
            net=allsum(v["net"] for v in a)
            rank[arm]=dict(net=net,winning=sum((q["net"] or 0)>0 for q in a),n=sum(q["n"] for q in a),
                  stress=allsum(v["stress"]["net"] for v in items),sol=allsum(v["hold_sol"] for v in a),
                  latest=a[-1]["net"],omitted=net-max(v["best"] for v in a) if net is not None else None)
        def winner(test):
            options=[arm for arm,v in rank.items() if v["net"] is not None and v["n"] and test(arm,v)]
            return max(options,key=lambda i:(rank[i]["net"],-i),default=None)
        def resilient(k,v):
            return v["net"]>0 and v["winning"]>=3 and v["omitted"]>0 and (v["stress"] or 0)>0
        blocked=last if last and (rank[last]["latest"] or 0)<0 else None
        decision=dict(cash=None,fixed=10,leader=winner(lambda i,v:True),positive=winner(lambda i,v:v["net"]>0),
                      resilient=winner(resilient),proof=winner(lambda i,v:resilient(i,v) and v["n"]>=100 and v["net"]>v["sol"]),
                      retire=winner(lambda i,v:i!=blocked and v["net"]>0))
        if mkt.g=="majors":decision["exclude"]=13
        for arm,v in rank.items():
            exports["Trailing"].append([mkt.g,month,when[0],arm,v["n"],v["winning"],
                *(usd(v[k]) for k in ("net","stress","sol","omitted","latest")),blocked==arm,
                ",".join(sorted(k for k,a in decision.items() if a==arm))])
        for mode,arm in decision.items():exports["Choices"].append([mkt.g,month,when[0],mode,arm,blocked if mode=="retire" else None])
        output.append(dict(asof=month,earliest=when[0],end=shift(month,1),blocked=blocked,
                           decision=decision,rank={str(a):v for a,v in rank.items()}))
        last=decision["retire"]
    return output


def account_exports(exports,g,q,sol):
    key=[g,q["policy"],q["scenario"],q["division"]]
    x=q["first_gap"]
    exports["Accounts"].append([*key,"unpriced" if x else "complete",q["closes"],q["month_count"],q["skip"],
        usd(q["net"]),usd(None if x else START+q["net"]),*(usd(q[k]) for k in
        ("closed_net","cost","locked","draw","settled_high","without_trade","without_month")),usd(sol),
        x["symbol"] if x else "",utc(x["unknown"]) if x else ""])
    for rep in q["reports"]:
        exports["Months"].append([*key,rep["month"],rep["arm"],rep["closes"],usd(rep["net"]),
            usd(rep["settled"] if rep["net"] is not None else None),usd(rep["held"]),
            *(rep["audit"].get(k,0) for k in ("signals","overlap","month_end","too_small","time","stop","no_entry","unpriced","cash_month"))])
    for d,sym,b,e,why,a,*values in q["trades"]:
        exports["Sales"].append([*key,utc(d),sym,utc(b),utc(e),why,a,*map(usd,values)])


def compare_exports(exports):
    result={}
    for k,expected in exports.items():
        rows=Counter(tuple(map(txt,row)) for row in expected)
        n=0
        for row in readcsv(k+".csv"):
            value=tuple(row.values())
            ok(rows[value]>0,"unexpected exported row",k,value)
            rows[value]-=1
            n+=1
        ok(sum(rows.values())==0,"missing rows",k)
        result[k]=n
    return result


def compare_accounts(mkt,plans,source,cases,splits,exports):
    months=mkt.eval
    sol={name:mkt.sol(months[0],shift(months[-1],1),bp,fee) for name,bp,fee in cases}
    ok(sol==source["sol"] and [ts(months[0])+HOUR,ts(shift(months[-1],1))-HOUR]==source["sol_bounds"],"SOL benchmark")
    lookup={(q["policy"],q["scenario"],q["division"]):q for q in source["portfolios"]}
    ok(len(lookup)==len(source["portfolios"])==len(plans[0]["decision"])*len(cases)*len(splits),"unique accounts")
    categories=Counter()
    activity=Counter()
    distinct=set()
    summary={}
    for mode in plans[0]["decision"]:
        schedule=[(q["asof"],q["decision"][mode]) for q in plans]
        for case in cases:
            for split in splits:
                q=run(mkt,schedule,case,split)
                q["policy"]=mode
                expected=lookup[mode,case[0],split]
                ok(expected==q,"path mismatch",mkt.g,mode,case[0],split,[k for k in q if q[k]!=expected[k]])
                account_exports(exports,mkt.g,q,sol[case[0]])
                if q["first_gap"]:
                    categories["unknown"]+=1
                    gap=q["first_gap"]
                    ok(gap["symbol"]=="ORCAUSDC" and utc(gap["entry"])=="2025-11-12 19:00" and
                       utc(gap["unknown"])=="2025-11-12 22:00" and gap["month"]=="2025-11","gap time")
                    ok(q["net"] is None and q["without_month"] is None and q["without_trade"] is None,"unknown result")
                elif q["closes"]:
                    categories["with_sales"]+=1
                else:
                    ok(q["net"]==0 and q["skip"]==len(months) and q["cost"]==0 and q["events"]=={"cash_month":len(months)},"idle path")
                    categories["idle"]+=1
                for i,(month,arm) in enumerate(schedule):
                    if i>=len(q["reports"]):
                        activity["after_gap_planned_cash" if arm is None else "after_gap_planned_rule"]+=1
                        continue
                    rep=q["reports"][i]
                    if rep["net"] is None:activity["month_with_gap"]+=1
                    elif rep["arm"] is None:activity["chose_cash"]+=1
                    elif rep["closes"]>0:activity["sold"]+=1
                    else:
                        ok(mkt.g=="solana" and mode=="leader" and month=="2025-08" and arm==12 and not rep["audit"],"quiet month")
                        activity["no_signal"]+=1
                for trade in q["trades"]:distinct.add((trade[0],trade[1],trade[3]))
                if q["trades"] and not q["first_gap"] and max(v["net"] for v in q["reports"])<=0:
                    ok(mode=="resilient" and mkt.g=="majors","all-negative exception")
                    categories["traded_no_profitable_month"]+=1
                if case[0]=="standard" and split=="no_split":
                    summary[mode]={k:q[k] for k in ("closes","winners","skip","net","without_trade","without_month","first_gap")}
    checks={}
    for mode in summary:
        ref=lookup[mode,"standard","no_split"]
        higher=lookup[mode,"stress","no_split"]
        n=ref["net"]
        benchmarks={k:lookup[k,"standard","no_split"]["net"] for k in ("fixed","leader","positive")}
        benchmarks.update(cash=0,sol=sol["standard"])
        vs={k:n-v if n is not None and v is not None else None for k,v in benchmarks.items()}
        tests=dict(complete=n is not None and higher["net"] is not None,history=ref["closes"]>=100,
                   beats_cash=(n or 0)>0,beats_fixed=(vs["fixed"] or 0)>0,beats_sol=(vs["sol"] or 0)>0,
                   omit_best=(ref["without_trade"] or 0)>0,omit_month=(ref["without_month"] or 0)>0,
                   resilient=(higher["net"] or 0)>0)
        checks[mode]=dict(tests=tests,vs=vs,research_only=all(tests.values()))
    ok(checks==source["tests"] and not any(v["research_only"] for v in checks.values()),"research filters")
    result=dict(accounts=len(lookup),categories=categories,months=activity,distinct_combinations=len(distinct),
                standard_no_split=summary,sol=sol,max_confirmed_high=max(x["settled_high"] for x in lookup.values()),
                scheduled_months=len(months),calendar_start=months[0],calendar_end=months[-1],
                incomplete_six_month_scores=sum(v["net"] is None for q in plans for v in q["rank"].values()),
                retirements=sum(q["blocked"] is not None for q in plans),decision_points=len(mkt.arms)*len(mkt.picks[1]))
    if mkt.g=="majors":
        fixed=lookup["fixed","standard","no_split"]
        schedule=[(month,10) for month in months]
        costlier=run(mkt,schedule,cases[0],slippage=.9985)
        best=max(fixed["trades"],key=lambda t:t[7])
        early=lookup["fixed","standard","immediate"]
        def december(policy):return next(q["net"]for q in lookup[policy,"standard","no_split"]["reports"]if q["month"]=="2025-12")
        result["examples"]=dict(best=best,minus_15bp_each_sale=costlier["net"],december_2025_retire_vs_positive=december("retire")-december("positive"),
                                immediate_core=early["locked"],immediate_growth=START+early["net"]-early["locked"])
        ok(costlier["net"]<0 and best[1]=="ZECUSDT" and best[7]==711066 and
           (fixed["winners"],fixed["net"],fixed["without_trade"],fixed["without_month"])==(45,77812,-633254,-275254),"broad claims")
        ok(early["locked"]==224298 and early["net"]==77812 and december("retire")-december("positive")==-193805,"examples")
        ok(all(t[1]!="ZECUSDT" for k,q in lookup.items()if k[0]=="exclude" for t in q["trades"]),"asset exclusion")
    return result


def main():
    from collections import defaultdict
    checks=release()
    parent=doc(ROOT/"protocol.json")["data"]
    settings=doc(RUN.parent/"Protocol.json")["design"]
    raw=doc(RUN/"results.json")
    ok(raw["research_shortlist"]==[] and raw["protocol"]==checks["round2b_anchors"]["corrected"],"protocol link")
    exports=defaultdict(list);baskets={}
    for g in ("majors","solana"):
        market=Market(g,parent)
        training(market,settings["scenarios"],exports)
        plans=plan_months(market,exports)
        source=raw["outcome"][g]
        ok(plans==source["months"],"selector",g)
        baskets[g]=compare_accounts(market,plans,source,settings["scenarios"],settings["splits"],exports)
        del market
    checks["public_rows"]=compare_exports(exports)
    checks["baskets"]=baskets
    ok(all(v["max_confirmed_high"]<16_000_000 for v in baskets.values()),"peak")
    page=(PUB/"Research.html").read_text("utf8")
    model=json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>',page,re.S)[1])
    for book in raw["outcome"].values():
        for q in book["portfolios"]:
            q["best"]=max(q.pop("trades"),key=lambda r:r[7],default=None)
    raw.update(labels=parent["arms"]+["Long hold excluding ZEC"],hours=parent["hours"]+[96],fees=parent["scenarios"])
    ok(raw==model,"embedded model")
    checks["html_payload"]="passed"
    checks["status"]="PASS for calculations"
    checks["auditor"]=sha(HERE/"audit.py")
    ok(sha(PUB/"SHA256SUMS")==PIN,"release changed")
    (HERE/"numbers.json").write_text(json.dumps(checks,indent=2)+"\n",encoding="utf8",newline="\n")
    print(checks["public_rows"])
    for g,b in baskets.items():print(g,{k:v for k,v in b.items() if k!="standard_no_split"})


if __name__=="__main__":main()
