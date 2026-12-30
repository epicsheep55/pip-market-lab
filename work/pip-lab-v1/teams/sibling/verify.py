"""Independent accounting. Add --sources to compare every sale with native R1 USDC prices."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
from math import floor
from pathlib import Path

D=Path(__file__).resolve().parent
LOCK="a977bcb0ed630997f049d4159ddd1f7789f795f9e813c3845aa0a702f487f33d"
REPORT="e5b3fbce113b2e8f62893ec90dbe95f2e99afe88b3d63ef92a47b1749e5484dd"
H=(24,12,24,12,48,12,24,24,12,96,24,24)
COST={"standard":(20,3100),"stress":(50,6200),"lower":(10,310)}
ASSETS=("BONK","JUP","ORCA","PYTH","RAY","SOL","WIF")
TIMES=("explore","validation","later")
BASE,START,MID,LATE,END=[int(datetime.fromisoformat(t).replace(tzinfo=timezone.utc).timestamp()) for t in
   ("2025-01-01","2025-01-08","2025-12-01","2026-06-01","2026-12-01")]


def require(b,comment):
    if not b:
        raise ValueError(comment)


def read(name,expected):
    f=D/name
    require(f.resolve()==f and f.parent==D and 0<f.stat().st_size<5_000_000,name)
    raw=f.read_bytes()
    require(sha256(raw).hexdigest()==expected,name)
    return raw


def source_chain():
    lock=json.loads(read("model-lock.json",LOCK))
    for f,h in lock["code"].items():
        read(f,h)
    report=json.loads(read("report.json",REPORT))
    require(report["pin"]==LOCK,"code seal")
    for f,h in report["files"].items():
        read(f,h)
    return report


def rows(name):
    with (gzip.open(D/name,"rt",encoding="ascii") if name.endswith(".gz") else
          (D/name).open(encoding="ascii")) as src:
        yield from csv.DictReader(src)


def occupancy():
    counts=defaultdict(Counter)
    pairs=defaultdict(set)
    clocks=defaultdict(set)
    choices={}
    for i,r in enumerate(rows("choices.csv.gz")):
        arm,t=int(r["arm"]),int(r["t"])
        require(t==START+i//12*21600 and arm==1+i%12,"tick order")
        phase="explore" if t<MID else "validation" if t<LATE else "later"
        require(phase==r["phase"],"phase")
        c,v,shared=r["usdc"],r["usdt"],r["usdt_shared"]
        require(all(not s or s in ASSETS for s in (c,v,shared)),"token")
        diff=("same" if c else "both_blank") if c==v else "added" if not c else "lost" if not v else "replaced"
        require(r["category"]==diff,"comparison")
        choices[t,arm]=(c,v,diff)
        groups=[diff]
        if v and not c and not shared:
            groups.append("added_needs_expansion")
        if r["usdc_history_missing"]=="1":
            groups.append("native_history_missing")
        for group in groups:
            for p in ("all",phase):
                key=p+"_"+group
                q=counts[key]
                q["n"]+=1
                if v or c:
                    pairs[key].add((t,v or c))
                    clocks[key].add(t)
                    if r["scheduled_status"]!="boundary":
                        q["within_phase"]+=1
                        if r["scheduled_status"]=="all_ontime":
                            q["timely"]+=1
                            if r["intervening_continuous"]=="True":
                                q["timely_continuous"]+=1
    require(len(choices) == (END-START)//21600*12,"decision count")
    for k in pairs:
        counts[k]["token_time_pairs"]=len(pairs[k])
        counts[k]["ticks"]=len(clocks[k])
    return choices,counts


def verify_sale(row,signal,lo,hi,prior,source=None):
    arm,feed,clock,cost=int(row["arm"]),row["feed"],row["timing"],row["cost"]
    cash=prior["cash"]
    t,a,b=map(int,(row["decision"],row["entry"],row["exit"]))
    reason=row["reason"]
    symbol=signal[feed=="usdt"]
    require(symbol and row["market"]==symbol+"USDC","market identity")
    target=a+H[arm-1]*3600
    require(prior["busy"]<t and lo<=t<a<=b<=target<hi and a==t+3600,"chronology")
    require((reason=="time" and b==target) or (reason=="stop" and b<target),"sale reason")
    bp,fixed=COST[cost]
    stake=min(620000,((min(820000,cash//10)-2*fixed)//10000)*10000)
    require(stake>=420000 and stake==int(row["principal_micro"]),"principal")
    ratio=float(row["gross_ratio"])
    require(ratio>0 and (reason!="stop" or ratio<=.85),"traded price ratio")
    if source is not None:
        market,engine=source
        pos=(t-BASE)//3600
        j=ASSETS.index(symbol)
        method,k,gross=engine.outcome(market,j,pos,H[arm-1])
        require(method==reason and BASE+3600*k==b and gross==ratio,"R1 sale reconciliation")
        if clock=="first_slot":
            require(market.book.first[j][pos+1]==0 and (reason=="stop" or market.book.first[j][k]==0),
                    "slow entry or exit in first-slot sensitivity")
    net=floor(stake*((10000-bp)/10000)**2*ratio)-stake-2*fixed
    require(net==int(row["net_micro"]) and cash+net==int(row["cash_micro"]),"cash")
    prior["busy"]=b
    prior["cash"]+=net
    prior["peak"]=max(prior["peak"],cash+net)
    prior["draw"]=max(prior["draw"],prior["peak"]-prior["cash"])
    prior["gains"].append(net)
    prior["why"][signal[2]]+=1


def ledger(choices,source):
    info={}
    for r in rows("wallets.csv"):
        phase,arm,feed,clock,fee=r["phase"],int(r["arm"]),r["feed"],r["timing"],r["cost"]
        key=(phase,arm,feed,clock,fee)
        require(phase in TIMES and 1<=arm<=12 and feed in ("usdc","usdt") and clock in ("r1","first_slot")
                and fee in COST and key not in info,"path identifier")
        info[key]=dict(cash=8000000,peak=8000000,draw=0,busy=-1,gains=[],meta=r,why=Counter())
    require(len(info)==432,"wallets")
    dates={"explore":(START,MID),"validation":(MID,LATE),"later":(LATE,END)}
    for r in rows("trades.csv.gz"):
        key=(r["phase"],int(r["arm"]),r["feed"],r["timing"],r["cost"])
        verify_sale(r,choices[int(r["decision"]),key[1]],*dates[key[0]],info[key],source)
    grouped=defaultdict(Counter)
    for key,z in info.items():
        p,a,feed,clock,cost=key
        r,g=z["meta"],z["gains"]
        q=grouped["_".join([p,feed,clock,cost])]
        q["rules"]+=1
        require(int(r["closed"])==len(g) and int(r["wins"])==sum(x>0 for x in g) and
                int(r["closed_net_micro"])==sum(g) and z["draw"]==int(r["draw_micro"]),"closed amounts")
        q["closed_trades"]+=len(g)
        for k,v in z["why"].items():
            q[k+"_closed"]+=v
        if r["unresolved_at"]:
            q["unresolved"]+=1
            q[r["gap_reason"]]+=1
            require(not any(r[k] for k in ("end_micro","net_micro","without_best_micro")) and
                    r["gap_market"].endswith("USDC") and int(r["unresolved_at"])>z["busy"],"unresolved")
        else:
            q["complete"]+=1
            q["positive"]+=sum(g)>0
            require(int(r["net_micro"])==sum(g) and int(r["end_micro"])==z["cash"],"final cash")
            require(r["without_best_micro"]==(str(sum(g)-max(g)) if len(g)>1 else ""),"omit best")
    return grouped


def audit(sources=False):
    doc=source_chain()
    book=None
    if sources:
        import model as m
        class Adapter:
            def __init__(self, native):
                self.book=native
            def col(self,j,i,k):
                bar=self.book.usdc(j,i)
                require(bar is not None,"unexpected gap in closed position")
                return bar[k]
        book=(Adapter(m.bars.native()),m.sim)
    choices,stats=occupancy()
    for p in ("all",*TIMES):
        agg=doc["aggregate"][p]
        for key in ("same","both_blank","added","lost","replaced","added_needs_expansion"):
            require(stats[p+"_"+key]["n"]==agg["decisions"].get(key,0),"decision aggregate")
        for key in ("same","added","replaced","native_history_missing"):
            require(agg["timing"][key].get("timely_and_continuous",0)==stats[p+"_"+key]["timely_continuous"],
                    "endpoint coverage")
    return dict(choices=stats,accounts=ledger(choices,book))


if __name__=="__main__":
    a=argparse.ArgumentParser()
    a.add_argument("--sources",action="store_true")
    a.add_argument("--write",action="store_true")
    args=a.parse_args()
    result=audit(args.sources)
    target=D/"reconciliation.json"
    data=(json.dumps(result,indent=2,sort_keys=True)+"\n").encode()
    if args.write and not target.exists():
        with target.open("xb") as f:
            f.write(data)
    require(target.read_bytes()==data,"reconciliation")
    print("Verified all 33,216 rule decisions, 432 wallet cases and every simulated USDC sale.")
