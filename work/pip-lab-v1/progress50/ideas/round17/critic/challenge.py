"""Independent monthly cash-flow audit. Read only six pinned study files."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, UTC
from fractions import Fraction
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv
import json
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LIMITS = {"early": ("2024-07-08", "2025-07-25"), "later": ("2025-08-01","2026-12-28"),
          "recent": ("2026-08-01","2026-12-28")}
COLS = "period micro month complete c_sales d_sales c_net d_net c_open d_open c_cash d_cash".split()
UNIT = 10**12
EIGHT = 8 * UNIT


def source():
    raw = (HERE.parent/"Inputs.json").read_bytes()
    assert sha256(raw).hexdigest() == "651073c5c704f19f8773b00a0c7a91aabfbd8dcc715d9906a73b130209fde33a"
    assert sha256((HERE.parent/"Scope.md").read_bytes()).hexdigest() == "b5fd908be07fb102e006e3056cc87e5a939f3e1661f404d29cff033531a591f2"
    pins = json.loads(raw)
    assert set(pins)=={x+"/"+y for x in ["support","continuation"]
                       for y in ["Agreement.json","Sales.csv","Accounts.csv"]}
    entries = {name:(ROOT/name).read_bytes() for name in pins}
    for name,content in entries.items():
        assert sha256(content).hexdigest()==pins[name],name
    return entries


def ticks(value):
    v = Fraction(value)*UNIT
    assert v.denominator==1
    return v.numerator


def fmt(v):
    a,b=divmod(abs(v),UNIT)
    return ("-" if v<0 else "")+f"{a}.{b:012d}"


def stamp(st):
    instant=datetime.fromisoformat(st)
    assert instant.tzinfo==UTC and instant.strftime("%Y-%m-%dT%H:00Z")==st
    return instant


def buckets(rows,period):
    start,end=(stamp(s+"T00:00Z") for s in LIMITS[period])
    state=EIGHT
    previous=None
    events=[]
    records=[]
    for r in rows:
        entry,exit=map(stamp,(r["entry"],r["exit"]))
        decision=stamp(r["decision"])
        assert start<=decision<entry<=exit<end and entry-decision==timedelta(hours=1)
        assert previous is None or decision>previous
        previous=exit
        debit,credit,net=map(ticks,(r["debit"],r["credit"],r["net"]))
        assert debit>0 and credit>=0 and credit-debit==net
        extra=Fraction(r["micro"])/10**6
        q=Fraction(r["units"])
        assert ticks(q*Fraction(r["buy"])*Fraction(1001,1000)+extra)==debit
        assert ticks(q*Fraction(r["sell"])*Fraction(999,1000)-extra)==credit
        state+=credit-debit
        assert state==ticks(r["settled"])
        events.extend(((entry,-debit),(exit,credit)))
        records.append((entry,exit,debit,net))
    cash=EIGHT
    realized=0
    cursor=0
    left=start
    bins={}
    while left<end:
        first=left.replace(day=1)
        next_month=(first+timedelta(days=32)).replace(day=1)
        boundary=min(next_month,end)
        while cursor<len(events) and events[cursor][0]<boundary:
            cash+=events[cursor][1]
            cursor+=1
        closed=[n for e,x,d,n in records if left<=x<boundary]
        realized+=sum(closed)
        pending=[d for e,x,d,n in records if e<boundary<=x]
        assert len(pending)<=1 and EIGHT+realized-cash==sum(pending)
        bins[left.strftime("%Y-%m")]=(int(first==left and boundary==next_month),len(closed),
                                       sum(closed),sum(pending),cash)
        left=boundary
    assert cursor==len(events) and cash==state==EIGHT+realized
    return bins


def parse(files,folder):
    def table(name):
        return list(csv.DictReader(StringIO(files[folder+"/"+name+".csv"].decode("ascii")),strict=True))
    agreement=json.loads(files[folder+"/Agreement.json"])
    a,s=table("Accounts"),table("Sales")
    if folder=="support":
        assert agreement["aligned"] is True and agreement["accounts"]==len(a) and agreement["sales"]==len(s)
    else:
        assert agreement["coverage"]["Accounts"]==len(a) and agreement["coverage"]["Sales"]==len(s)
        assert agreement["skipped_unresolved"]==0
        print("Original continuation qualification",agreement["passed"])
    def keep(r):
        return r["period"] in LIMITS and r["micro"] in ("0","200") and r.get("strategy","plurality")=="plurality"
    accounts={}
    for r in a:
        if keep(r):
            k=r["period"],r["micro"]
            assert k not in accounts and r["unresolved"]=="0" and r.get("missing","0")=="0"
            accounts[k]=r
    ledgers=defaultdict(list)
    for r in s:
        if keep(r):
            ledgers[r["period"],r["micro"]].append(r)
    assert len(accounts)==6 and accounts.keys()==ledgers.keys()
    windows={}
    for k,acc in accounts.items():
        sales=ledgers[k]
        wins=buckets(sales,k[0])
        assert len(sales)==int(acc["sales"])==sum(v[1] for v in wins.values())
        net=sum(v[2] for v in wins.values())
        assert ticks(acc["cash"])==EIGHT+net
        assert sum(ticks(r["gross"]) for r in sales)==ticks(acc["gross"])
        assert ticks(acc["gross"])-ticks(acc["cost"])==net
        assert sum(ticks(r["net"])>0 for r in sales)==int(acc["positive"])
        if folder=="support":
            assert net==ticks(acc["total_net"])
            assert int(acc["sale_months"])==sum(v[1]>0 for v in wins.values())
            assert int(acc["positive_months"])==sum(v[2]>0 for v in wins.values())
            assert int(acc["negative_months"])==sum(v[2]<0 for v in wins.values())
        windows[k]=wins
    print(folder,"reconciled accounts",len(accounts),"sales",sum(map(len,ledgers.values())))
    return accounts,windows


def summary(period,micro,rows):
    full=[r for r in rows if r["complete"]]
    assert len(full)=={"early":11,"later":16,"recent":4}[period]
    def best(side):
        positive=[r for r in full if r[side]>0]
        return max(positive,key=lambda r:r[side])["month"] if positive else None
    result=dict(period=period,micro=micro,complete=len(full),
                positive=sum(r["c_net"]>0 for r in full),
                ahead=sum(r["c_net"]>r["d_net"] for r in full),
                both=sum(r["c_net"]>max(0,r["d_net"]) for r in full),
                c_best=best("c_net"),d_best=best("d_net"))
    for scope,group in (("whole",rows),("full",full)):
        c,d=(sum(r[s] for r in group) for s in ("c_net","d_net"))
        c_less=sum(r["c_net"] for r in group if r["month"]!=result["c_best"])
        d_same=sum(r["d_net"] for r in group if r["month"]!=result["c_best"])
        d_less=sum(r["d_net"] for r in group if r["month"]!=result["d_best"])
        for k,v in dict(c=c,d=d,c_less=c_less,d_less=d_less,d_same=d_same,
                        lead=c-d,lead_less=c_less-d_same).items():
            result[scope+"_"+k]=fmt(v)
        for k,v in dict(c_flip=c>0>=c_less,d_flip=d>0>=d_less,
                        lead_flip=c-d>0>=c_less-d_same).items():
            result[scope+"_"+k]=int(v)
    return result


def save(name,rows,fields):
    dest=HERE/name
    buffer=StringIO(newline="")
    writer=csv.DictWriter(buffer,fieldnames=fields,lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    raw=buffer.getvalue().encode("ascii")
    if not dest.exists():
        with dest.open("xb") as out:
            out.write(raw)
    assert dest.read_bytes()==raw
    print(name,len(rows),sha256(raw).hexdigest())


def run():
    inputs=source()
    c,cm=parse(inputs,"continuation")
    d,dm=parse(inputs,"support")
    rows,sums=[],[]
    for p in LIMITS:
        for m in ("0","200"):
            key=(p,m)
            assert ticks(c[key]["control"])==ticks(d[key]["cash"])
            assert ticks(c[key]["delta"])==ticks(c[key]["cash"])-ticks(d[key]["cash"])
            assert cm[key].keys()==dm[key].keys()
            block=[]
            for month in cm[key]:
                x,y=cm[key][month],dm[key][month]
                assert x[0]==y[0]
                block.append(dict(zip(COLS,(p,m,month,x[0],x[1],y[1],x[2],y[2],
                                                   x[3],y[3],x[4],y[4]),strict=True)))
            sums.append(summary(p,m,block))
            rows.extend(block)
    assert len(rows)==len({(r["period"],r["micro"],r["month"]) for r in rows})==70
    print("Open debits",Counter(k for r in rows for k in ("c_open","d_open") if r[k]))
    for r in rows:
        for name in COLS[6:]:
            r[name]=fmt(r[name])
    save("Months.csv",rows,COLS)
    save("Sensitivity.csv",sums,list(sums[0]))


if __name__=="__main__":
    assert sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
    if not __debug__:
        raise RuntimeError("Assertions required")
    run()
