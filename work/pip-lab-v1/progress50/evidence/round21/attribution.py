"""Sum existing signed sales. The source ordering in each pair is signal, execution."""
from collections import Counter,defaultdict
from datetime import datetime,timedelta
from decimal import Decimal as D
from itertools import product
from pathlib import Path
import csv
import hashlib
import io
import json
import sys

ROOT=Path(__file__).resolve().parent
CALC=ROOT/"calculator"
BASE=ROOT.parents[1]
KU,BN="kucoin","binance"
WINDOWS={"full":"2025-08-01T00:00Z","restart":"2026-08-01T00:00Z"}
END="2026-12-01T00:00Z"
MODES=("daily","continuation")
FEES=("0","200")
SOURCES=(KU,BN)
KEYS=set(product(WINDOWS,SOURCES,SOURCES,MODES,FEES))
OLD=ROOT.parent/"round7/calculator/Choices.csv"
TRANSFER=BASE/"transfer/Nominations.csv"
PINS={
    BASE/"source/Plan.md":"c7cee948f3e265dfe054a42bddf22443416b5a0db95fb82217003c1384435420",
    OLD:"2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200",
    TRANSFER:"fba2bfc1b57aabf26a9a5bba1c31ea567ca9cae62e24988ce18866b8b22b68d4",
    CALC/"Frozen.json":"e312662bc31d036623be57e12dd52d216cf1834ee66b45f8c30cac2f546e027d",
}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def rows(p):
    with p.open(encoding="utf-8-sig",newline="") as f:
        yield from csv.DictReader(f,strict=True)


def schedule(start):
    t=datetime.fromisoformat(start)
    while t<datetime.fromisoformat(END):
        yield t.strftime("%Y-%m-%dT%H:%MZ")
        t+=timedelta(hours=6)


def check_choices():
    for p,pin in PINS.items():
        assert sha(p)==pin,p
    frozen=json.loads((CALC/"Frozen.json").read_bytes())
    assert sha(CALC/"decisions.py")==frozen["source_sha256"]
    for key,root in (("inputs",BASE),("outputs",CALC)):
        for file,pin in frozen[key].items():
            assert sha(root/file)==pin,file
    times=list(schedule(WINDOWS["full"]))
    assert len(times)==1948
    prior={r["decision_utc"]:r["plurality"] for r in rows(OLD)
           if r["period"]=="later" and r["decision_utc"]<END}
    assert list(prior)==times
    transferred=defaultdict(dict)
    for r in rows(TRANSFER):
        if r["period"]=="shared_b":
            d=transferred[r["rule"]]
            assert r["decision_utc"] not in d
            d[r["decision_utc"]]=r["symbol"]
    weekly=transferred["robustness/omit_jump"]
    assert list(weekly)==times
    assert all(not s or s==transferred["original"][t] for t,s in weekly.items())
    # Count the already sealed choices only. No indicator or selector is computed here.
    ideas=defaultdict(dict)
    for r in rows(CALC/"BinanceIdeas.csv"):
        t,s,rule=r["decision_utc"],r["symbol"],r["rule"]
        assert rule not in ideas[t]
        ideas[t][rule]=s
    assert set(ideas)==set(times)
    names=set(ideas[times[0]])
    assert len(names)==8 and all(set(group)==names for group in ideas.values())
    picked={}
    for t,r in zip(times,rows(CALC/"Choices.csv"),strict=True):
        assert r["decision_utc"]==t and r[KU]==prior[t]
        counts=Counter(v for v in (weekly[t],*ideas[t].values()) if v)
        highest=max(counts.values(),default=0)
        names=[s for s,v in counts.items() if v==highest and v>=2]
        assert r[BN]==(names[0] if len(names)==1 else ""),t
        picked[t]=r
    for source in SOURCES:
        series=",".join(r[source] for r in picked.values())
        assert hashlib.sha256(series.encode("ascii")).hexdigest()==frozen["schedules"][source]
    report={r["window"]:r for r in frozen["overlap"]}
    for window,start in WINDOWS.items():
        values=[picked[t] for t in schedule(start)]
        agreed=sum(bool(r[KU]) and r[KU]==r[BN] for r in values)
        conflicts=sum(bool(r[KU] and r[BN]) and r[KU]!=r[BN] for r in values)
        only_k=sum(bool(r[KU]) and not r[BN] for r in values)
        only_b=sum(bool(r[BN]) and not r[KU] for r in values)
        archived=report[window]
        assert (agreed,conflicts,only_k,only_b)==tuple(archived[n] for n in (
            "common","conflicts","kucoin_only","binance_only"))
        assert agreed+conflicts+only_k+only_b==archived["union_reviews"]
        assert archived["union_reviews"]+conflicts==archived["union_pairs"]
        print(window,"reviews, same pick, conflicting pick, KuCoin only, Binance only, nonblank union",
              len(values),agreed,conflicts,only_k,only_b,agreed+conflicts+only_k+only_b)
    return picked


def key(r):
    return tuple(r[f] for f in ("window","signal","execution","mode","micro"))


def recorded(file):
    groups=defaultdict(list)
    for r in rows(CALC/file):
        groups[key(r)].append(r)
    assert groups.keys()==KEYS,file
    return groups


def account(k,r,ledger,logs,picks):
    window,signal,execution,mode,micro=k
    assert r["missing"]==r["unresolved"]=="0" and D(r["outstanding_debit"])==0,k
    assert int(r["sales"])==len(ledger)
    for instant,record in zip(schedule(WINDOWS[window]),logs,strict=True):
        assert record["decision"]==instant and record["symbol"]==picks[instant][signal]
        assert record["status"] not in ("missing","missing_entry","unresolved","blocked")
    available=peak=D(8)
    drawdown=D(0)
    by_symbol,gains=Counter(),[]
    previous=""
    entries={}
    for t in ledger:
        d,entry,exit_at,symbol=t["decision"],t["entry"],t["exit"],t["symbol"]
        assert symbol and symbol==picks[d][signal]
        assert WINDOWS[window]<=d<entry<=exit_at<END and previous<d,k
        previous=exit_at
        assert datetime.fromisoformat(entry)==datetime.fromisoformat(d)+timedelta(hours=1)
        assert datetime.fromisoformat(d)+timedelta(hours=25)<datetime.fromisoformat(END)
        n=int(t["extended"])
        assert mode=="continuation" or n==0
        due=datetime.fromisoformat(entry)+timedelta(hours=24*(n+1))
        assert datetime.fromisoformat(exit_at)<=due<datetime.fromisoformat(END)
        assert t["reason"]==("time" if datetime.fromisoformat(exit_at)==due else "stop")
        amount=D(t["credit"])-D(t["debit"])
        assert amount==D(t["net"])
        gains.append(amount)
        by_symbol[symbol]+=amount
        available+=amount
        peak=max(peak,available)
        drawdown=max(drawdown,peak-available)
        assert available==D(t["settled"])
        assert (entry,symbol) not in entries
        entries[entry,symbol]=t
    assert available==D(r["cash"]) and drawdown==D(r["drawdown"])
    assert available-max(D(0),max(gains))==D(r["no_best"])
    assert available-max(D(0),max(by_symbol.values()))==D(r["no_asset"])
    return available,entries


def match(a,b):
    common=sorted(a.keys() & b.keys())
    counts=Counter()
    for c in common:
        x,y=a[c],b[c]
        quantities=D(x["units"])==D(y["units"])
        when=x["exit"]==y["exit"]
        reason=when and x["reason"]==y["reason"]
        counts["units"]+=quantities
        counts["exits"]+=when
        counts["exit_reason"]+=reason
        counts["units_exit"]+=quantities and when
        counts["units_exit_reason"]+=quantities and reason
    return dict(matched_entries=len(common),**counts)


def attribute(picks):
    receipt=CALC/"Receipt.json"
    assert sha(receipt)=="46c5ad792dd7ab2463241cfa28e10aa65a7756d08b988256ad2c05182c193e51"
    result=json.loads(receipt.read_bytes())
    assert not result["missing"] and not result["unresolved"] and not result["failures"]
    assert sha(CALC/"accounts.py")==result["source_sha256"]
    for folder,items in ((BASE,result["inputs"]),(CALC,result["outputs"])):
        for file,pin in items.items():
            assert sha(folder/file)==pin,file
    accounts=recorded("Accounts.csv")
    sales=recorded("Sales.csv")
    reviews=recorded("Reviews.csv")
    values,entries={},{}
    comparable={(r["window"],r["execution"],r["micro"]):D(r["settled"]) for r in rows(CALC/"Passive.csv")}
    assert set(comparable)==set(product(WINDOWS,SOURCES,FEES))
    fills={}
    for k in sorted(KEYS):
        row,=accounts[k]
        values[k],entries[k]=account(k,row,sales[k],reviews[k],picks)
        window,signal,execution,mode,micro=k
        mark=D(row["passive"])
        assert comparable[window,execution,micro]==mark
        if mode=="continuation":
            daily=accounts[window,signal,execution,"daily",micro][0]
            assert D(row["daily"])==D(daily["cash"])
            assert values[k]-D(row["daily"])==D(row["longer_minus_daily"])
        for t in sales[k]:
            identity=(execution,mode,micro,t["entry"],t["symbol"],D(t["units"]),D(t["cap"]))
            result=(D(t["buy"]),D(t["debit"]),t["exit"],t["reason"],D(t["sell"]),D(t["credit"]))
            assert fills.setdefault(identity,result)==result,(k,identity)
    output=[]
    for window,mode,fee in product(WINDOWS,MODES,FEES):
        kk,bk,kb,bb=((window,x,y,mode,fee) for x,y in ((KU,KU),(BN,KU),(KU,BN),(BN,BN)))
        # Each step changes one source. Booked profits give a separate identity for each step.
        def step(left,right):
            pooled=lambda k:sum((D(t["net"]) for t in sales[k]),D(0))
            change=pooled(right)-pooled(left)
            assert change==values[right]-values[left]
            return change
        sf,es=step(kk,bk),step(bk,bb)
        ef,ss=step(kk,kb),step(kb,bb)
        delta=step(kk,bb)
        assert delta==sf+es==ef+ss and ss-sf==es-ef
        item=dict(window=window,mode=mode,micro=fee,kk=values[kk],bk=values[bk],
            kb=values[kb],bb=values[bb],delta=delta,signal_first=sf,execution_second=es,
            execution_first=ef,signal_second=ss,**match(entries[kk],entries[bb]))
        output.append(item)
    print("32 accounts",sum(map(len,sales.values())),"sales",sum(map(len,reviews.values())),"reviews")
    return output


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    picks=check_choices()
    if sys.argv[1:]==["--choices"]:
        return
    data=attribute(picks)
    buf=io.StringIO()
    writer=csv.DictWriter(buf,fieldnames=list(data[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
    encoded=buf.getvalue().encode("utf-8")
    dest=ROOT/"Attribution.csv"
    if sys.argv[1:]==["--save"]:
        with dest.open("xb") as f:
            f.write(encoded)
    assert dest.read_bytes()==encoded
    assert sha(dest)=="8220bc78d49947dacf123a413eb9a9a7b5da687e3c8714f78f73d44aba2463fb"
    print("Attribution.csv",sha(dest))


if __name__=="__main__":
    main()
