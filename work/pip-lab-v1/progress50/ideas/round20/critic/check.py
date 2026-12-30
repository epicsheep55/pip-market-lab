"""Single reconciliation of existing filtered and control monthly ledgers."""
from collections import defaultdict
from datetime import datetime, UTC, timedelta
from fractions import Fraction
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv
import json
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
PINS={"feasible/Receipt.json":"deec620551be221ad6e80aec6213241fd05925615f964c4f271d9a07a74f957c",
      "feasible/Accounts.csv":"3bccf9850494eb1c83adab06087b163367d1f29483fd9f6cc370c39df81ca819",
      "feasible/Sales.csv":"74ab84d5af237b6bece50a836f07a043a779b0a0f9bf28086cadd36f58ba72c7",
      "ideas/round17/Monthly.csv":"8cd53b7818fb5341eb188ef7e778e89710e1266b6d3092d3695b86d130a9faaa"}
S=10**12
FIELDS="period mode micro month complete filtered control sales open cash".split()


def number(text):
    value=Fraction(text)*S
    assert value.denominator==1
    return value.numerator


def fmt(v):
    a,b=divmod(abs(v),S)
    return ("-" if v<0 else "")+f"{a}.{b:012d}"


def stamp(raw):
    t=datetime.fromisoformat(raw)
    assert t.tzinfo==UTC and t.strftime("%Y-%m-%dT%H:00Z")==raw
    return t


def run():
    inputs={k:(ROOT/k).read_bytes() for k in PINS}
    for name,blob in inputs.items():
        assert sha256(blob).hexdigest()==PINS[name],name
    receipt=json.loads(inputs["feasible/Receipt.json"])
    def table(name):
        if name.startswith("feasible/"):
            assert PINS[name]==receipt["files"][Path(name).name]
        return list(csv.DictReader(StringIO(inputs[name].decode("ascii")),strict=True))
    accounts=table("feasible/Accounts.csv")
    sales=table("feasible/Sales.csv")
    controls=table("ideas/round17/Monthly.csv")
    assert len(sales)==receipt["lengths"]["Sales"]==1708 and len(accounts)==receipt["lengths"]["Accounts"]==12
    assert len(controls)==70
    def key(r):
        return r["period"],r["mode"],r["micro"]
    lookup=defaultdict(list)
    schedule=defaultdict(list)
    for r in sales:
        lookup[key(r)].append(r)
    for r in controls:
        schedule[r["period"],r["micro"]].append(r)
    assert len({key(r) for r in accounts})==len(accounts)==len(lookup)
    results=[]
    print("period mode micro full ahead best full_net full_less whole_net whole_less carried")
    for account in accounts:
        p,mode,m=key(account)
        assert mode in ("daily","continuation") and m in ("0","200")
        tag="d" if mode=="daily" else "c"
        calendar=schedule[p,m]
        assert calendar and account["unresolved"]==account["missing"]=="0"
        positions=[]
        running=8*S
        for r in lookup[p,mode,m]:
            entry,exit=map(stamp,(r["entry"],r["exit"]))
            assert entry<=exit and (not positions or positions[-1][1]<entry)
            debit,credit,net=map(number,(r["debit"],r["credit"],r["net"]))
            assert net==credit-debit and debit>0
            running+=net
            assert running==number(r["settled"])
            positions.append((entry,exit,debit,credit,net))
        assert len(positions)==int(account["sales"]) and running==number(account["cash"])
        realized=reference=0
        last=None
        block=[]
        for control in calendar:
            lo=stamp(control["start"]+"T00:00Z")
            hi=stamp(control["end_exclusive"]+"T00:00Z")
            assert (last is None or last==lo) and lo<hi and lo.strftime("%Y-%m")==control["month"]
            last=hi
            complete=int(lo.day==1 and hi==(lo.replace(day=1)+timedelta(days=32)).replace(day=1))
            assert complete==int(control["complete"])
            closings=[net for e,x,d,c,net in positions if lo<=x<hi]
            open_debits=[d for e,x,d,c,net in positions if e<hi<=x]
            assert len(open_debits)<=1
            paid=sum(d for e,x,d,c,net in positions if e<hi)
            received=sum(c for e,x,d,c,net in positions if x<hi)
            cash=8*S+received-paid
            realized+=sum(closings)
            reference+=number(control[tag+"_net"])
            assert cash==8*S+realized-sum(open_debits)
            assert 8*S+reference-number(control[tag+"_open"])==number(control[tag+"_cash"])
            block.append(dict(period=p,mode=mode,micro=m,month=control["month"],complete=complete,
                              filtered=sum(closings),control=number(control[tag+"_net"]),
                              sales=len(closings),open=sum(open_debits),cash=cash))
        assert sum(r["sales"] for r in block)==len(positions) and block[-1]["open"]==0
        assert 8*S+realized==running and 8*S+reference==number(account["control"])
        assert realized-reference==number(account["delta"])
        claim=receipt["tests"]["|".join((p,mode,m))]
        assert claim["cash"]==(realized>0) and claim["reference"]==(realized>reference)
        full=[r for r in block if r["complete"]]
        total=sum(r["filtered"] for r in full)
        ahead=sum(r["filtered"]>r["control"] for r in full)
        best=max((r for r in full if r["filtered"]>0),key=lambda r:r["filtered"],default=None)
        omit=best["filtered"] if best else 0
        print(p,mode,m,len(full),ahead,best["month"] if best else "none",fmt(total),
              fmt(total-omit),fmt(realized),fmt(realized-omit),sum(r["open"]>0 for r in block))
        if p=="recent" and mode=="continuation":
            for row in block:
                print(row["month"],fmt(row["filtered"]),fmt(row["control"]),fmt(row["open"]))
        results.extend(block)
    assert len(results)==len({tuple(r[k] for k in FIELDS[:4]) for r in results})==140
    buf=StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=FIELDS,lineterminator="\n")
    writer.writeheader()
    for row in results:
        writer.writerow({k:fmt(v) if k in ("filtered","control","cash","open") else v for k,v in row.items()})
    content=buf.getvalue().encode("ascii")
    dest=HERE/"Months.csv"
    if not dest.exists():
        with dest.open("xb") as f:
            f.write(content)
    assert dest.read_bytes()==content
    print(len(results),"rows",sha256(content).hexdigest())


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode):
        raise SystemExit("Use Python 3.12 -B")
    run()
