"""Daily paired-signal challenger. Only the released action opens historical files."""
from collections import Counter, defaultdict
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[2]
PRIOR=HERE.parents[1]/"round25"/"critic"
CODE="32b99786e4cd71670de07eb42bf6cc2de9db7fa1fb1e3706818f1c358e3be892"
SALES="1f916550d9338dc01161f421b6c56f79740ba4b7dccf6a7a9476b807d56b3963"
PLAN="69bad9eae77526ef266ded0c32037eb6dea4811a880639b85babae975c0770ad"
RELEASE="9e7fd32f8b772e9d19e4a871a638d8dd0bbb7fc7991aca696f36a0b56c44af38"
REVIEWS="c1e8b7948b23a827bb988fd4907712b87760065027948a4a31264e8a27e1b158"
assert sha256((PRIOR/"check.py").read_bytes()).hexdigest()==CODE
lib=runpy.run_path(str(PRIOR/"check.py"))
# Read-only prices, rule constraints and liquidation primitives from my prior
# independent checker. Its weekly allowance, scheduler and writers are unused.
iso,fmt,quote,gate,liquidate=(lib[k] for k in ("iso","money","quote","gate","liquidate"))
START,END,NAMES,FEEDS,TABLES=(lib[k] for k in ("START","END","NAMES","FEEDS","TABLES"))
MIN,MAX,Withheld=(lib[k] for k in ("MIN","MAX","Withheld"))
RAW="units buy sell debit credit net gross cap".split()


def keep(name,raw,create):
    path=HERE/name
    if create and not path.exists():
        with path.open("xb") as stream:
            stream.write(raw)
    assert path.read_bytes()==raw,name
    return sha256(raw).hexdigest()


def seal(plan,create):
    assert plan==PLAN
    lib["verified"](HERE.parent/"Plan.md",plan)
    lib["verified"](HERE.parent/"Freeze.json",RELEASE)
    obj=dict(plan=plan,release=RELEASE,prior_reviews=REVIEWS,code=sha256(Path(__file__).read_bytes()).hexdigest(),prior_code=CODE,
             prior_daily=SALES,inputs=lib["PINS"],schema=TABLES,
             cases=[[w,f,m] for w in START for f in FEEDS for m in (0,200)])
    return keep("Frozen-v2.json",(json.dumps(obj,indent=2)+"\n").encode(),create)


def dual(x,y):
    assert x in ("",*NAMES) and y in ("",*NAMES)
    return x if x and x==y else ""


def combine(picks):
    clocks=list(range(START["full"],END,6))
    assert set(picks)==set(FEEDS) and all(list(picks[f])==clocks for f in FEEDS)
    paired={d:dual(picks["kucoin"][d],picks["binance"][d]) for d in clocks}
    assert len(paired)==1948 and sum(d>=START["restart"] for d in paired)==488
    return paired


def verified_schedule(create):
    pin=lib["sealed"]("progress50/source/Choices.json")["files"]["Picks.csv"]
    ballots={f:{} for f in FEEDS}
    for i,line in enumerate(lib["table"](BASE/"source/Picks.csv",pin)):
        d=START["full"]+i*6
        assert line["decision"]==iso(d) and d<END
        for f in FEEDS:
            ballots[f][d]=line[f]
    agreed=combine(ballots)
    text=StringIO(newline="")
    out=csv.writer(text,lineterminator="\n")
    out.writerow(["decision","kucoin","binance","consensus","reason"])
    for d,s in agreed.items():
        a,b=(ballots[f][d] for f in FEEDS)
        reason=("same" if s else "conflict" if a and b else
                "only_kucoin" if a else "only_binance" if b else "both_blank")
        out.writerow([iso(d),a,b,s,reason])
    print("Pre-account schedule",keep("Schedule.csv",text.getvalue().encode("ascii"),create))
    return agreed


def identity(feed,micro,decision,symbol,cap,units,buy,debit,end):
    return feed,micro,decision,symbol,cap,units,buy,debit,end


def index_lots(original):
    prior={}
    def append(feed,micro,row,origin):
        k=identity(feed,micro,row["decision"],row["symbol"],F(row["cap"]),F(row["units"]),
                   F(row["buy"]),F(row["debit"]),END)
        normalized={k:row[k] for k in ("entry","exit","reason")}
        normalized.update({k:F(row[k]) for k in RAW})
        assert normalized["credit"]-normalized["debit"]==normalized["net"]
        assert prior.setdefault(k,(origin,normalized))[1]==normalized,k
    for feed,ledger in original.items():
        for key,row in ledger.items():
            append(feed,key[2],row,"daily")
    receipt=lib["sealed"]("progress50/source/Receipt.json")
    for row in lib["table"](BASE/"source/Sales.csv",receipt["files"]["Sales.csv"]):
        if row["mode"]=="daily" and row["signal"]!=row["execution"]:
            append(row["execution"],int(row["micro"]),row,"crossed")
    for row in lib["table"](PRIOR/"Sales.csv",SALES):
        append(row["feed"],int(row["micro"]),row,"prior")
    # A prior rejection can be used only with that review's actual cap.
    # Prior balances establish reference caps only. No funds are carried over.
    for daily in (True,False):
        def read(name):
            if daily:
                path=BASE/"source"/(name+".csv")
                rows=lib["table"](path,receipt["files"][path.name])
                return (r for r in rows if r["mode"]=="daily")
            return lib["table"](PRIOR/(name+".csv"),SALES if name=="Sales" else REVIEWS)
        def group(row):
            return (row["window"],row.get("signal",""),row.get("execution",row.get("feed")),int(row["micro"]))
        lots={(group(row),row["decision"]):row for row in read("Sales")}
        previous={}
        for row in read("Reviews"):
            k=group(row)
            d=row["decision"]
            last,balance=previous.get(k,("",F(8)))
            assert last<d
            cap=min(MAX,balance/10)
            if row["status"] in ("close","open","bought"):
                ident=("gate",k[2],k[3],d,row["symbol"],cap,END)
                assert prior.setdefault(ident,row["status"])==row["status"]
            if row["status"]=="bought":
                lot=lots.pop((k,d))
                assert F(lot["cap"])==cap
                balance=F(lot["settled"])
            previous[k]=(d,balance)
        assert not lots
    return prior


def summarize(trades,benchmark):
    balance=peak=F(8)
    draw=F(0)
    by_coin=Counter()
    for r in trades:
        assert r["debit"]<=min(MAX,balance/10) and r["debit"]<=balance
        balance+=r["credit"]-r["debit"]
        assert balance==r["settled"]
        by_coin[r["symbol"]]+=r["net"]
        peak=max(peak,balance)
        draw=max(draw,peak-balance)
    gain=max([F(0),*by_coin.values()])
    top=min((k for k,v in by_coin.items() if v==gain and gain>0),default="")
    gross=sum((r["gross"] for r in trades),F(0))
    single=max([F(0)]+[r["net"] for r in trades])
    assert balance-gain==8+sum(r["net"] for r in trades if r["symbol"]!=top)
    return dict(sales=len(trades),cash=balance,passive=benchmark["passive"],no_best=balance-single,
                no_asset=balance-gain,top=top,missing=0,unresolved=0,control=benchmark["control"],
                positive=sum(r["net"]>0 for r in trades),stops=sum(r["reason"]=="stop" for r in trades),
                gross=gross,cost=gross+8-balance,drawdown=draw)


def check_day(feed,micro,d,s,book,rules,balance,last,prior):
    price=book[s]
    rule=rules[s]
    fee=F(micro,10**6)
    cap=min(MAX,balance/10,F(82,100))
    check_key=("gate",feed,micro,iso(d),s,cap,last)
    known=prior.get(check_key)
    if not gate(rule,quote(price,d-1)[3],cap,fee):
        assert known in (None,"close")
        return prior.setdefault(check_key,"close"),None
    lot=gate(rule,quote(price,d+1)[0],cap,fee)
    if not lot:
        assert known in (None,"open")
        return prior.setdefault(check_key,"open"),None
    assert prior.setdefault(check_key,"bought")=="bought"
    q,buy,debit=lot
    assert MIN<=q*buy<debit<=cap and cap<=balance and d+25<last
    assert debit==q*buy*F(1001,1000)+fee and debit+rule["step"]*buy*F(1001,1000)>cap
    record,exit=liquidate(rule,price,d+1,d+25,lot,fee)
    assert d+1<=exit<=d+25 and record["entry"]==iso(d+1)
    assert record["credit"]==q*record["sell"]*F(999,1000)-fee
    assert record["net"]==record["credit"]-debit
    record["cap"]=cap
    ident=identity(feed,micro,iso(d),s,cap,q,buy,debit,last)
    source="unseen"
    if ident in prior:
        source,other=prior[ident]
        assert other==record,(ident,other,record)
        record=other.copy()
    else:
        prior[ident]=("shared",record.copy())
    return "bought",(record,exit,source)


def audit(first,last,feed,micro,picks,book,rules,prior,benchmark,trail=None):
    cash=F(8)
    history=[]
    decisions=[]
    uses=Counter()
    blocked=set()
    due=None
    def pay():
        nonlocal due,cash
        assert due is not None
        cash+=due["credit"]
        due["settled"]=cash
        due=None
    for d in range(first,last,6):
        if due is not None and d not in blocked:
            pay()
        symbol=picks[d]
        if not symbol:
            state="blank"
        elif d in blocked:
            state="busy"
        elif d+25>=last:
            state="late"
        else:
            assert due is None
            state,purchase=check_day(feed,micro,d,symbol,book,rules,cash,last,prior)
            if purchase:
                details,ex,origin=purchase
                uses[origin]+=1
                if trail is not None:
                    trail.append((iso(d),symbol,fmt(details["cap"]),fmt(details["units"]),origin))
                due=dict(decision=iso(d),symbol=symbol,**details)
                history.append(due)
                cash-=due["debit"]
                assert cash>=0
                blocked.update(range(d+1,ex+1))
        decisions.append(dict(decision=iso(d),symbol=symbol,status=state))
    if due is not None:
        pay()
    assert all(a["exit"]<b["decision"] for a,b in zip(history,history[1:]))
    assert len(history)==sum(v["status"]=="bought" for v in decisions)
    assert len(decisions)==(last-first)//6 and cash==8+sum(r["net"] for r in history)
    summary=summarize(history,benchmark)
    assert summary["cash"]==cash
    return summary,history,decisions,uses


def historical(create):
    picks=verified_schedule(False)
    original,rules,benchmark,archive=lib["references"]()
    assert picks==combine(original)
    prior=index_lots(archive)
    outputs=defaultdict(list)
    trace=StringIO(newline="")
    writer=csv.writer(trace,lineterminator="\n")
    writer.writerow(["window","feed","micro","decision","symbol","cap","units","origin"])
    for feed in FEEDS:
        book={s:lib["Market"](raw) for s,raw in lib["prices"](feed)}
        assert list(book)==NAMES
        for w,first in START.items():
            for m in (0,200):
                bench=benchmark[w,feed,m]
                trail=[]
                a,t,v,counts=audit(first,END,feed,m,picks,book,rules,prior,bench,trail)
                writer.writerows((w,feed,m,*row) for row in trail)
                key=dict(window=w,feed=feed,micro=m)
                outputs["Accounts"].append(dict(key,**a))
                outputs["Sales"].extend(dict(key,**r) for r in t)
                outputs["Reviews"].extend(dict(key,**r) for r in v)
                print(w,feed,m,len(t),dict(counts))
        del book
    assert len(outputs["Accounts"])==8 and len(outputs["Reviews"])==9744
    print("Origins",keep("Origins.csv",trace.getvalue().encode("ascii"),create))
    for name,fields in TABLES.items():
        text=StringIO(newline="")
        writer=csv.DictWriter(text,fieldnames=fields,lineterminator="\n")
        writer.writeheader()
        for row in sorted(outputs[name],key=lambda v:(v["window"],v["feed"],v["micro"],v.get("decision",""))):
            assert set(row)==set(fields)
            writer.writerow({k:fmt(v) for k,v in row.items()})
        print(name,len(outputs[name]),keep(name+".csv",text.getvalue().encode("ascii"),create))


def synthetic():
    assert dual("SOL","SOL")=="SOL"
    assert not any(dual(a,b) for a,b in (("",""),("SOL",""),("","SOL"),("BTC","SOL")))
    rule={k:F(v) for k,v in dict(minimum=".001",maximum=100,step=".001",tick=".01",
                                  quote_min=".1",min_funds=".1",quote_max=100).items()}
    market={h:(F(100),)*4 for h in range(-1,72)}
    known={"control":F(8),"passive":F(8)}
    picks={d:"SOL" if d in (0,6,30,36,60) else "" for d in range(0,72,6)}
    old={}
    def fixture():
        return audit(0,72,"kucoin",0,picks,{"SOL":market},{"SOL":rule},old,known)
    a,t,v,u=fixture()
    assert len(t)==2 and a["cash"]==F("7.9952") and a["drawdown"]==F(".0048")
    assert [v[d//6]["status"] for d in (0,6,12,30,36,60)]==["bought","busy","blank","bought","busy","late"]
    assert u["unseen"]==2 and fixture()[3]["shared"]==2
    k=next(k for k in old if k[0]!="gate")
    for pos in (4,5):
        changed=list(k)
        changed[pos]/=2
        assert tuple(changed) not in old
    old.clear()
    market[-1]=market[7]=(F(350),)*4
    a,t,v,u=fixture()
    assert v[0]["status"]=="close" and v[1]["status"]=="open" and len(t)==1
    old.clear()
    market[31]=(F(100),F(100),F("85.085"),F(100))
    a,t,v,u=fixture()
    assert t[0]["reason"]=="stop" and t[0]["sell"]==F("84.99") and v[6]["status"]=="bought"
    assert len(t)==2 and t[0]["entry"]==t[0]["exit"]
    market[37]=None
    try:
        fixture()
    except Withheld as err:
        assert err.debit==0
    else:
        raise AssertionError("Missing entry accepted")
    market[37]=(F(100),)*4
    market[38]=None
    try:
        fixture()
    except Withheld as err:
        assert err.debit>0
    else:
        raise AssertionError("Missing sale mark accepted")
    print("Synthetic checks passed")


if __name__=="__main__":
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit("Run Python 3.12 -B -I -S")
    action,*args=sys.argv[1:]
    assert action in ("test","seal","schedule","released","verify")
    if action in ("test","seal"):
        synthetic()
        if action=="seal":
            print(seal(args[0],True))
    elif action=="schedule":
        plan,frozen=args
        assert seal(plan,False)==frozen
        agreed=verified_schedule(True)
        print("Choices only",len(agreed),sum(bool(s) for s in agreed.values()),
              sum(bool(s) for d,s in agreed.items() if d>=START["restart"]))
    else:
        plan,frozen=args
        assert seal(plan,False)==frozen
        try:
            historical(action=="released")
        except Withheld as reason:
            keep("Withheld.txt",(str(reason)+"\n").encode(),True)
            raise
