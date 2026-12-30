"""PIP-170. Offline fixed-ticket replay with precommitted inputs and immutable outputs."""
import csv
import datetime as dt
import hashlib
import io
import json
import math
import struct
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "breezy_check"
DATA = HERE.parents[1] / "inputs"
PIN = "e1ad7afd0cb0e242f581788d675cd425f1edd68f6a382d22a776ea116b3b9aee"
H = 3600
FOUR = 4*H
START,BUY = 8_000_000,620_000
RULES = dict(original=(1,1),entry=(4,1),exit=(1,3),both=(4,3))
FEES = dict(standard=(20,3100),stress=(50,6200))
ASSETS = ("BTC","ETH","SOL")
FIELDS = "rule window case decision symbol entry sale reason score stake buy_debit sale_credit gross_pnl net_pnl cash".split()
A,B,C,D = [int(dt.datetime.fromisoformat(d+"-01T00:00:00+00:00").timestamp())
           for d in ("2024-08","2025-08","2026-02","2026-08")]
PERIODS = dict(full=(A,D),explore=(A,B),validation=(B,C),later=(C,D))


def check(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def readj(path):
    return json.loads(path.read_bytes())


def js(doc):
    return (json.dumps(doc, indent=2, sort_keys=True, allow_nan=False)+"\n").encode("ascii")


def save(name, raw):
    path = HERE/name
    check(path.resolve()==path and path.parent==HERE,"output")
    if not path.exists():
        with path.open("xb") as f:
            f.write(raw)
    check(path.read_bytes()==raw, "changed "+name)
    return digest(path)


def seal(create):
    check(digest(HERE/"Freeze.json")==PIN,"method")
    for fname,sha in readj(HERE/"Freeze.json")["sha256"].items():
        check(digest(HERE/fname)==sha,fname)
    files = {"test.py":digest(HERE/"test.py"),"Freeze.json":PIN}
    if create and not (HERE/"Code.json").exists():
        save("Code.json",js(dict(sha256=files,UTC=dt.datetime.now(dt.UTC).isoformat())))
    check(readj(HERE/"Code.json")["sha256"]==files,"code changed")


def load():
    meta = readj(DATA/"majors.json")
    raw = (DATA/"majors.bin").read_bytes()
    n = meta["hours"]
    check(meta["start"]+n*H==meta["end"]==D,"end")
    check(hashlib.sha256(raw).hexdigest()==meta["sha"],"binary")
    bars = {}
    packet = struct.Struct("<7d")
    for s in ASSETS:
        block = meta["symbols"].index(s+"USDT")*n
        series = {}
        for i in range(n):
            candle = packet.unpack_from(raw,packet.size*(i+block))
            if any(candle):
                op,hi,lo,cl,volume,count,taker = candle
                check(all(map(math.isfinite,candle)) and 0<lo<=min(op,cl)<=max(op,cl)<=hi
                      and 0<=taker<=volume and volume>0 and count>0 and count.is_integer(),"bar")
                series[meta["start"]+i*H]=(op,lo)
        bars[s]=series
    calendar = {}
    with (OLD/"Calendar.csv").open(newline="") as f:
        rows = iter(csv.DictReader(f))
        for d in range(A,D,FOUR):
            status, scores, rank = set(),{},{}
            for s in ASSETS[:2]:
                r = next(rows)
                check(r["symbol"]==s and int(r["decision"])==d,"order")
                status.add(r["status"])
                if r["status"]=="ready":
                    v = int(r["score"])
                    scores[s]=v
                    eligible = v>=5 or v>=3 and float(r["change24_pct"])>=-1
                    check(eligible==bool(int(r["qualified"])) and v==int(r["long"])-int(r["short"]),"signals")
                    if eligible:
                        rank[s]=(v,int(r["extreme"]),s=="BTC")
            state = "warmup" if "warmup" in status else "ranked" if len(scores)==2 else "missing_history"
            leader = max(rank,key=rank.get,default=None) if state=="ranked" else None
            calendar[d]=(state,leader,scores,len(rank)==2)
        check(next(rows,None) is None,"end of calendar")
    return bars,calendar,{s:n-len(series) for s,series in bars.items()}


def allowed(cash,fee):
    return BUY+2*fee<=min(820000,cash//10)


def proceeds(bp,fee,ratio):
    return math.floor(BUY*((10000-bp)/10000)**2*ratio)-fee


def replay(bars,calendar,rule,window,case,start,end):
    buy_count,sell_count=RULES[rule]
    bp,fee=FEES[case]
    cash=peak=START
    draw=0
    orders=[]
    leader=held=first=pending=missing=None
    streak=fading=0
    audit=Counter(dict.fromkeys(("decisions warmup missing_history ranked both positive_choice busy "
                                "positive_while_busy flat_no_choice too_small no_entry late bought "
                                "wait_entry wait_exit recovered_exit").split(),0))
    for t in range(start,end,H):
        if t%FOUR==0:
            state,pick,scores,dual=calendar[t]
            audit["decisions"]+=1
            audit[state]+=1
            audit["both"]+=int(dual and state=="ranked")
            audit["positive_choice"]+=int(pick is not None)
            streak=0 if pick is None else streak+1 if leader==pick else 1
            leader=pick
            if held:
                audit["busy"]+=1
                audit["positive_while_busy"]+=int(bool(pick))
                if held not in scores:
                    missing={"kind":"exit_signal","when":t}
                    break
                if scores[held]<=0:
                    fading+=1
                    if fading>=sell_count:
                        due,why=t+H,"trend"
                    else:
                        audit["wait_exit"]+=1
                else:
                    audit["recovered_exit"]+=int(fading>0)
                    fading=0
            elif pick is None:
                audit["flat_no_choice"]+=1
            elif streak<buy_count:
                audit["wait_entry"]+=1
            elif t+H>=end-H:
                audit["late"]+=1
            elif not allowed(cash,fee):
                audit["too_small"]+=1
            else:
                pending=(t,pick,scores[pick])
        if pending and pending[0]+H==t:
            decision,s,score=pending
            pending=None
            if t not in bars[s]:
                audit["no_entry"]+=1
                continue
            check(held is None and cash>=BUY+2*fee,"buy")
            audit["bought"]+=1
            cash-=BUY+fee
            held,entry,price=s,t,bars[s][t][0]
            first=first or (s,t)
            fading=0
            due,why=end-H,"boundary"
        if held is None:
            continue
        if t not in bars[held]:
            missing={"kind":"open" if t==due else "held","when":t}
            break
        op,low=bars[held][t]
        if t==due:
            ratio=op/price
        elif low<=.85*price:
            why,ratio="stop",min(.85,op/price)
        else:
            continue
        credit=proceeds(bp,fee,ratio)
        cash+=credit
        peak=max(peak,cash)
        draw=max(draw,peak-cash)
        orders.append(dict(zip(FIELDS,(rule,window,case,decision,held,entry,t,why,score,BUY,BUY+fee,
                                        credit,math.floor(BUY*ratio)-BUY,credit-BUY-fee,cash),strict=True)))
        held=None
    if missing:
        missing.update(symbol=held,entry=entry,debit=BUY+fee)
    check(not pending and bool(held)==bool(missing),"dangling event")
    check(audit["bought"]==len(orders)+bool(missing),"coverage")
    check(sum(audit[k] for k in "busy flat_no_choice wait_entry late too_small no_entry bought".split())
          ==audit["decisions"],"decision partition")
    def hold(s,buy):
        if all(t in bars[s] for t in range(buy,end,H)):
            return proceeds(bp,fee,bars[s][end-H][0]/bars[s][buy][0])-BUY-fee
        return None
    controls={s:hold(s,start+H) for s in ASSETS}
    controls["first"]=hold(*first) if first else None
    def total(field):
        return sum(r[field] for r in orders)
    net=total("net_pnl")
    gross=total("gross_pnl")
    best=max((r["net_pnl"] for r in orders),default=None)
    by_symbol={s:dict(sales=sum(r["symbol"]==s for r in orders),
                      net=sum(r["net_pnl"] for r in orders if r["symbol"]==s)) for s in ASSETS[:2]}
    reasons=Counter(r["reason"] for r in orders)
    check(net==total("sale_credit")-total("buy_debit")==cash-START+(BUY+fee if missing else 0),"cash")
    fixed=len(orders)*2*fee
    return dict(rule=rule,window=window,case=case,left_utc=start,end_exclusive_utc=end,bp=bp,fee=fee,
                cash=cash,closed_net=net,net=None if missing else net,sales=len(orders),
                ordinary_or_stop=len(orders)-reasons["boundary"],gross=gross,fixed=fixed,other_cost=gross-net-fixed,
                gross_wins=sum(r["gross_pnl"]>0 for r in orders),wins=sum(r["net_pnl"]>0 for r in orders),
                best=best,without_best=net-max(0,best or 0) if orders else None,
                by_symbol=by_symbol,boundaries=reasons["boundary"],stops=reasons["stop"],draw=draw,
                sale_credits=total("sale_credit"),buy_debits=total("buy_debit"),controls=controls,
                first_symbol=first[0] if first else None,first_entry=first[1] if first else None,
                audit=dict(audit),unresolved=missing),orders


def comparisons(paths,trades):
    def index(rows):
        return {(r["entry"],r["symbol"]):r for r in rows}
    def partition(d,keys):
        return dict(sales=len(keys),gross=sum(d[k]["gross_pnl"] for k in keys),net=sum(d[k]["net_pnl"] for k in keys))
    result=[]
    for w in PERIODS:
        for case in FEES:
            before=paths["original",w,case]
            orig=index(trades["original",w,case])
            for rule in ("entry","exit","both"):
                after=paths[rule,w,case]
                new=index(trades[rule,w,case])
                shared=orig.keys() & new.keys()
                matched={"both_original":partition(orig,shared),"both_changed":partition(new,shared),
                         "only_original":partition(orig,orig.keys()-shared),"only_changed":partition(new,new.keys()-shared)}
                diff=dict(rule=rule,window=w,case=case,paired_entries=matched)
                if None not in (before["net"],after["net"]):
                    gain=after["net"]-before["net"]
                    gross=after["gross"]-before["gross"]
                    savings=before["gross"]-before["net"]-after["gross"]+after["net"]
                    check(gain==gross+savings,"gross bridge")
                    diff.update(delta_net=gain,delta_gross=gross,saved_cost=savings,
                                thinned_original=before["net"]*len(new)/len(orig) if 0<len(orig) and len(new)<=len(orig) else None)
                result.append(diff)
    return result


def decide(paths,w):
    b,x,y=[paths[k,w,c] for k,c in (("original","standard"),("both","standard"),("both","stress"))]
    checks=dict(complete=all(a["net"] is not None and None not in a["controls"].values() for a in (b,x,y)),
                enough_sales=min(x["ordinary_or_stop"],y["ordinary_or_stop"])>=100,
                less_churn=x["sales"]<b["sales"],beats_original=x["net"] is not None and b["net"] is not None and x["net"]>b["net"],
                beats_cash=(x["net"] or 0)>0,beats_holds=x["net"] is not None and all(h is not None and h<x["net"] for h in x["controls"].values()),
                positive_less_best=x["net"] is not None and (x["without_best"] or 0)>0,stress_positive=(y["net"] or 0)>0)
    return dict(window=w,checks=checks,passed=all(checks.values()))


def fixtures():
    tests=[]
    def verify(name,condition):
        check(condition,name)
        tests.append(name)
    def demo(signals,mutations=None,rule="both"):
        last=FOUR*len(signals)
        bars={s:{t:(100.,95.) for t in range(0,last,H)} for s in ASSETS}
        for hour,val in (mutations or {}).items():
            if val is None:
                del bars["BTC"][hour*H]
            else:
                bars["BTC"][hour*H]=val
        table={}
        for i,state in enumerate(signals):
            pick={"B":"BTC","E":"ETH"}.get(state)
            scores={} if state=="?" else {"BTC":{"B":5,"E":1,"+":1,"-":-1,"0":0}[state],"ETH":6 if state=="E" else 0}
            table[i*FOUR]=("ranked" if scores else "missing_history",pick,scores,False)
        return replay(bars,table,rule,"demo","standard",0,last)
    sig="BBBB0-0"
    p,r=demo(sig,{25:(102.,60.)})
    verify("12h to confirm buy and 8h to confirm exit, ignore sale-hour low",r[0]["entry"]==13*H and r[0]["sale"]==25*H and r[0]["reason"]=="trend")
    verify("positive held score cancels two weak observations",demo("BBBB00+000")[1][0]["sale"]==37*H)
    verify("changed leader resets entry",demo("BBBEBBBB")[1][0]["entry"]==29*H)
    verify("missing pair resets entry",demo("BBB?BBB")[0]["sales"]==0)
    verify("no history outside reset",demo("BBB")[0]["sales"]==0)
    verify("forced sale excluded",demo("BBBB")[0]["ordinary_or_stop"]==0 and demo("BBBB")[0]["boundaries"]==1)
    verify("exit gap unknown",demo(sig,{25:None})[0]["net"] is None)
    verify("held gap unknown",demo(sig,{14:None})[0]["cash"]==START-BUY-3100 and demo(sig,{14:None})[0]["net"] is None)
    verify("missing score unknown",demo("BBBB?")[0]["unresolved"]["kind"]=="exit_signal")
    verify("entry gap cancels",demo(sig,{13:None})[0]["cash"]==START and demo(sig,{13:None})[0]["audit"]["no_entry"]==1)
    verify("stop at touch on purchase bar",demo(sig,{13:(100.,85.)})[1][0]["gross_pnl"]==-93000)
    verify("stop on decision before ordinary sale at worse open",demo(sig,{24:(75.,70.)})[1][0]["gross_pnl"]==-155000)
    verify("held blocks purchase even on stop hour, leader keeps counting", [r["entry"] for r in demo("BBBBBB",{16:(75.,70.)})[1]]==[13*H,21*H])
    verify("fixed ticket threshold",allowed(6262000,3100) and not allowed(6261999,3100))
    verify("higher fee threshold",allowed(6324000,6200) and not allowed(6323999,6200))
    verify("flat round trip costs money",demo(sig)[0]["net"]==-8678)
    return tests


def run():
    tests=fixtures()
    bars,calendar,missing=load()
    paths,trades={},{}
    for rule in RULES:
        for w,times in PERIODS.items():
            for case in FEES:
                key=rule,w,case
                paths[key],trades[key]=replay(bars,calendar,*key,*times)
    old=readj(OLD/"Results.json")
    for p in old["paths"]:
        got=paths["original",p["window"],p["case"]]
        for name,val in p.items():
            if name=="audit":
                check(all(got[name][k]==v for k,v in val.items()),"prior audit")
            else:
                check(got[name]==val,"prior summary "+name)
    all_sales=[r for rows in trades.values() for r in rows]
    def serialize(rows,fields):
        f=io.StringIO(newline="")
        writer=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore",lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        return f.getvalue().encode()
    baseline=serialize([r for r in all_sales if r["rule"]=="original"],FIELDS[1:])
    check(baseline==(OLD/"Sales.csv").read_bytes(),"prior ledger")
    decision=[decide(paths,w) for w in ("validation","later")]
    summary=dict(units="microdollars and Unix UTC seconds",missing_hours=missing,paths=list(paths.values()),
                 checks=decision,passed=all(x["passed"] for x in decision),fixtures=tests,
                 calendar_times=len(calendar),repeated_sale_rows=len(all_sales),
                 distinct_trades=len({(r["entry"],r["symbol"],r["sale"]) for r in all_sales}))
    files={"Code.json":digest(HERE/"Code.json"),"Sales.csv":save("Sales.csv",serialize(all_sales,FIELDS)),
           "Results.json":save("Results.json",js(summary)),"Comparisons.json":save("Comparisons.json",js(comparisons(paths,trades)))}
    save("Receipt.json",js(dict(sha256=files,baseline_sales_sha256=hashlib.sha256(baseline).hexdigest(),
         baseline_sales_rows=baseline.count(b"\n")-1,baseline_paths=len(old["paths"]),synthetic_tests=len(tests))))
    for p in paths.values():
        print(*(p[k] for k in "rule window case sales stops boundaries gross net cash without_best".split()))
    print(decision)


if __name__=="__main__":
    check(sys.version_info[:2]==(3,12),"Python 3.12")
    check(sys.argv[1:] in (["seal"],["check"],["run"]),"choose seal, check or run")
    if sys.argv[1]=="check":
        print(fixtures())
    else:
        seal(sys.argv[1]=="seal")
        if sys.argv[1]=="run":
            run()
