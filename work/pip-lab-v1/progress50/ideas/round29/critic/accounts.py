"""Independent PIP-336 payment ledger on verified full-cap price keys only."""
from collections import Counter
from datetime import datetime,UTC
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[2]
ARCHIVE=BASE/"robustness/round29"
CHECK="45649cca50ffe81decebbda33ada500df2e47f3ae4db22eee1708f7bab82aaa2"
SCHEDULE="3d6f225658e5ee088c555060806e1b64def1e364bf6fb4c13398728f00b3e800"
ORIGINAL="c4f5bbb8e08faa489a9f6c88c2e7fbeb1b7c09cc371bf8c4273059c843ee177a"
RELEASE="1e27c677762e355eda67de721ef71184293556bb0b07345b6464e7268b04ef77"
PRICES="9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42"
LOTS="058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e"
assert sha256((HERE/"check.py").read_bytes()).hexdigest()==CHECK
selection=runpy.run_path(str(HERE/"check.py"))
lib=selection["lib"]
iso,verified,table,START,END,NAMES,FEEDS,TABLES=(lib[k] for k in (
    "iso","verified","table","START","END","NAMES","FEEDS","TABLES"))
CAP=F(62,100)
MIN=F(42,100)
BUY=F(1001,1000)
SELL=F(999,1000)
AMOUNTS="units buy sell debit credit net gross".split()


def freeze(create):
    assert selection["freeze"](selection["PLAN"],False)==ORIGINAL
    verified(HERE/"Scheduled.json",SCHEDULE)
    verified(HERE.parent/"Freeze.json",RELEASE)
    meta=dict(selection=ORIGINAL,schedule=SCHEDULE,code=sha256(Path(__file__).read_bytes()).hexdigest(),
              release=RELEASE,lots=LOTS,prices=PRICES,records=TABLES)
    return selection["save"]("Arithmetic.json",(json.dumps(meta,indent=2)+"\n").encode(),create)


def controls():
    receipt=lib["sealed"]("progress50/source/Receipt.json")
    control={}
    for r in table(BASE/"source/Accounts.csv",receipt["files"]["Accounts.csv"]):
        if r["mode"]!="daily" or r["signal"]!=r["execution"]:
            continue
        key=r["window"],r["execution"],int(r["micro"])
        assert key not in control and r["missing"]==r["unresolved"]=="0"
        control[key]=dict(passive=F(r["passive"]),control=F(r["cash"]))
    assert len(control)==8
    return control


def prices(original):
    proof=json.loads(verified(ARCHIVE/"Prices.json",PRICES))
    assert proof["table"]==LOTS and F(proof["cap"])==CAP
    assert proof["missing"]==proof["unresolved"]==0
    expected={(f,m,iso(d),s) for f in FEEDS for m in (0,200)
              for d,s in original[f].items() if s and d+25<END}
    lots={}
    for row in table(ARCHIVE/"Opportunities.csv",LOTS):
        key=row["feed"],int(row["micro"]),row["decision"],row["symbol"]
        assert key in expected and key not in lots
        assert row["status"] in ("ok","close","open")
        lots[key]=row
    assert lots.keys()==expected and len(lots)==proof["size"]
    for col,section in (("origin","origin"),("status","statuses")):
        assert Counter(x[col] for x in lots.values())==proof[section]
    return lots


def at(stamp):
    date=datetime.fromisoformat(stamp)
    t,rem=divmod(int(date.timestamp()),3600)
    assert date.tzinfo==UTC and not rem and iso(t)==stamp
    return t


def amounts(row,d,m,r,cap):
    assert row["status"]=="ok" and cap==CAP and row["entry"]==iso(d+1)
    end=at(row["exit"])
    assert d+1<=end<=d+25 and row["reason"]==("time" if end==d+25 else "stop")
    q,b,s,x,y,n,g=[F(row[k]) for k in AMOUNTS]
    charge=F(m,10**6)
    assert q>=r["minimum"] and q<=r["maximum"] and q%r["step"]==0
    stress=((b*F(85,100)*SELL)//r["tick"])*r["tick"]
    for price in (b,s,stress):
        assert price>0 and price%r["tick"]==0
        assert max(r["quote_min"],r["min_funds"])<=q*price<=r["quote_max"]
    assert MIN<=b*q<x<=cap
    assert b*q*BUY+charge==x and x+b*r["step"]*BUY>cap
    assert s*q*SELL-charge==y and y-x==n<=g
    # Bound the gross move by both directional ticks, without repricing a bar.
    assert s/SELL-b/BUY<=g/q<(s+r["tick"])/SELL-(b-r["tick"])/BUY
    if row["reason"]=="stop":
        assert s<=stress
    return dict(decision=iso(d),symbol=row["symbol"],entry=row["entry"],exit=row["exit"],
        reason=row["reason"],units=q,buy=b,sell=s,debit=x,credit=y,net=n,gross=g,cap=cap),end


def calculate(first,last,feed,micro,picks,offers,rules,ref):
    balance=F(8)
    busy=first-1
    sales=[]
    reviews=[]
    pending=None
    def settle():
        nonlocal balance,pending
        balance+=pending["credit"]
        pending["settled"]=balance
        pending=None
    for d in range(first,last,6):
        if pending is not None and d>busy:
            settle()
        symbol=picks[d]
        if not symbol:
            flag="blank"
        elif d<=busy:
            flag="busy"
        elif d+25>=last:
            flag="late"
        else:
            assert pending is None
            cap=min(balance/10,CAP)
            if cap!=CAP:
                raise lib["Withheld"](d,"smaller cap requires its own verified lot")
            key=feed,micro,iso(d),symbol
            if key not in offers:
                raise lib["Withheld"](d,"missing archived opportunity")
            row=offers[key]
            assert (row["feed"],int(row["micro"]),row["decision"],row["symbol"])==key
            flag=row["status"]
            if flag=="ok":
                pending,busy=amounts(row,d,micro,rules[symbol],cap)
                assert busy<last
                sales.append(pending)
                balance-=pending["debit"]
                assert balance>=0
                flag="bought"
            else:
                assert flag in ("open","close") and not any(row[k] for k in AMOUNTS)
        reviews.append(dict(decision=iso(d),symbol=symbol,status=flag))
    if pending is not None:
        settle()
    assert balance==8+sum(row["net"] for row in sales)
    assert all(a["exit"]<b["decision"] for a,b in zip(sales,sales[1:]))
    assert len(sales)==sum(r["status"]=="bought" for r in reviews)
    summary=selection["prior"]["summarize"](sales,ref)
    assert summary["cash"]==balance and summary["cost"]>=0
    return summary,sales,reviews


def run(create):
    source=selection["nominations"]()
    schedules=selection["schedules"](SCHEDULE,source)
    offers=prices(source)
    previous=controls()
    raw=lib["sealed"]("teams/quantity_hold/Rules.json")
    rules={s:{k:F(v) for k,v in rule.items()} for s,rule in raw.items()}
    assert set(rules)==set(NAMES)
    dataset={k:[] for k in TABLES}
    for w,start in START.items():
        for feed in FEEDS:
            for m in (0,200):
                key=dict(window=w,feed=feed,micro=m)
                a,s,v=calculate(start,END,feed,m,schedules[feed],offers,rules,previous[w,feed,m])
                dataset["Accounts"].append(dict(key,**a))
                dataset["Sales"].extend(dict(key,**r) for r in s)
                dataset["Reviews"].extend(dict(key,**r) for r in v)
    assert len(dataset["Accounts"])==8 and len(dataset["Reviews"])==9744
    for name,fields in TABLES.items():
        selection["export"](name+".csv",dataset[name],fields,create)
    print(Counter(r["status"] for r in dataset["Reviews"]))


def synthetic():
    rule={k:F(v) for k,v in dict(minimum=".001",maximum=100,step=".001",tick=".01",
        quote_min=".1",min_funds=".1",quote_max=100).items()}
    key=lambda t:("kucoin",0,iso(t),"BTC")
    def sample(t):
        return dict(feed="kucoin",micro=0,decision=iso(t),symbol="BTC",status="ok",
            entry=iso(t+1),exit=iso(t+25),reason="time",units=".006",buy="100.10",sell="99.9",
            debit=".6012006",credit=".5988006",net="-.0024",gross="0")
    offers={key(t):sample(t) for t in (0,30)}
    picks={d:("BTC" if d in (0,6,30,60) else "") for d in range(0,72,6)}
    def fixture():
        return calculate(0,72,"kucoin",0,picks,offers,dict(BTC=rule),dict(control=F(8),passive=F(8)))
    a,s,v=fixture()
    assert a["cash"]==F("7.9952") and len(s)==2
    assert [v[i]["status"] for i in (0,1,2,5,10)]==["bought","busy","blank","bought","late"]
    for k,x in dict(units=".007",buy="100.101",sell="99.5",credit="1",debit="0",
                    entry=iso(0),exit=iso(26),reason="stop",gross=".4").items():
        bad=sample(0)
        bad[k]=x
        try:
            amounts(bad,0,0,rule,CAP)
        except AssertionError:
            continue
        raise AssertionError("corruption missed "+k)
    offers.pop(key(30))
    try:
        fixture()
    except lib["Withheld"]:
        pass
    else:
        raise AssertionError("missing offer accepted")
    print("Synthetic daily arithmetic, repeat purchase, missing key and nine malformed fields passed")


if __name__=="__main__":
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit("Use Python 3.12 -B -I -S")
    action,*args=sys.argv[1:]
    assert action in ("test","seal","released","verify")
    if action in ("test","seal"):
        synthetic()
        if action=="seal":
            print("Arithmetic seal",freeze(True))
    else:
        assert freeze(False)==args[0]
        try:
            run(action=="released")
        except lib["Withheld"] as err:
            selection["save"]("Withheld-account.txt",(str(err)+"\n").encode(),True)
            raise
