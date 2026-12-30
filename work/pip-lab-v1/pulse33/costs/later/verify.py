"""Synthetic tests for the independent checker. Never reads actual stock rows or operator scores."""
from decimal import Decimal as D, localcontext
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
R=run_path(str(HERE/"replay.py"))
MONTHS=R["MONTHS"]
ALL=R["SYMBOLS"]


def fictional():
    days=R["calendar"]()
    cal=["Date,Open,Close"]
    prices=["Date,"+",".join(ALL)]
    for d in days:
        cal.append(d+",09:30,"+("13:00" if d=="2026-11-27" else "16:00"))
        if d<"2026-12":
            prices.append(d+","+",".join("200" if k=="NVDA" and d>="2026-09-04" else "100"
                                         for k in ALL))
    targets={name:{month:{} for month in MONTHS} for name in R["RULES"]}
    for month in MONTHS:
        targets["ai_growth"][month]={"GOOGL" if month=="2026-08" else "NVDA":0.5}
        targets["index_trend"][month]={"SPY":1.0}
        targets["spy"][month]={"SPY":1.0}
        targets["fixed_ai"][month]={"NVDA":0.1,"GOOGL":0.1,"SPY":0.8}
        targets["equal"][month]={s:1/9 for s in R["SECTORS"]}
        targets["sectors_us"][month]={"XLF":0.25}
        targets["defensive"][month]={"XLB":0.25}
    return {"calendar.csv":("\n".join(cal)+"\n").encode(),"prices.csv":("\n".join(prices)+"\n").encode(),
            "targets.json":json.dumps(targets).encode()}


def verify():
    if sys.version_info[:2]!=(3,12) or not sys.flags.utf8_mode or not sys.flags.isolated or (
            not sys.flags.no_site or not sys.dont_write_bytecode or sys.flags.optimize):
        raise ValueError("Use Python 3.12 -X utf8 -B -I -S")
    for path,pin in R["PIN"].items():
        assert R["sha256"](path.read_bytes()).hexdigest()==pin,path.name
    items=[]
    def ok(name,passed):
        if not passed:
            raise AssertionError(name)
        items.append(name)
    def blocked(name,fn):
        try:
            fn()
        except R["Hold"]:
            ok(name,True)
        else:
            raise AssertionError(name)
    data=fictional()
    run=R["compute"](data)
    ok("all paths",run["scored_accounts"]==16 and run["status"]=="complete")
    ok("coverage",(run["calendar_sessions"],run["price_sessions"],run["scored_sessions"])==(378,357,84))
    cases=run["accounts"]
    ok("equal targets",cases["index_trend"]==cases["spy"])
    ok("cash",all(x["final"]=="40000" and x["fees"]==x["drawdown"]=="0"
                  and x["trades"]==x["losing_months"]==0 for x in cases["cash"].values()))
    item=cases["ai_growth"]["5"]
    ok("standard cash",item["final"]=="39956.011" and item["fees"]=="43.989")
    ok("after jump",[(t["date"],t["side"],t["gross"]) for t in item["events"]]==[
        ("2026-08-03","buy","20000"),("2026-09-01","sell","20000"),
        ("2026-09-04","buy","19989"),("2026-11-30","sell","19989")])
    ok("four fills",item["buys"]==item["sales"]==item["closures"]==2 and item["trades"]==4)
    ok("gross turnover",item["turnover"]=="79978")
    ok("monthly changes",[row["gain"] for row in item["months"]]==["-22","-21.989","0","0"])
    ok("month counts",item["losing_months"]==2 and item["months_above_or_equal_4000"]==0)
    ok("hand drawdown",item["drawdown_percent"]=="0.1099725")
    ok("stress cash",cases["ai_growth"]["20"]["final"]=="39836.164")
    ok("single liquidation",all(a["trades"]==2 and a["closures"]==1 for a in cases["spy"].values()))
    ok("costly scaled purchase",cases["equal"]["5"]["buys"]==9 and
       len({e["gross"] for e in cases["equal"]["5"]["events"] if e["side"]=="buy"})==1)
    ok("universe gaps evaluated",all(len(a["months"])==4 for v in cases.values() for a in v.values()))
    altered=dict(data)
    changed=data["prices.csv"].decode().splitlines()
    changed[1]=changed[1].replace(",100,",",,",1)
    altered["prices.csv"]="\n".join(changed).encode()
    gap=R["compute"](altered)
    ok("absent warmup",gap["scored_accounts"]==12 and gap["missing"]=={"GOOGL":["2025-07-01"]})
    ok("other rules insulated",gap["accounts"]["defensive"]==cases["defensive"])
    changed=data["prices.csv"].decode().splitlines()
    last=changed[-1].split(",")
    last[-1]="NaN"
    changed[-1]=",".join(last)
    altered["prices.csv"]="\n".join(changed).encode()
    gap=R["compute"](altered)
    ok("unselected ticker still required",gap["scored_accounts"]==10 and
       all(gap["accounts"][n]["5"]["status"]=="hold" for n in ("defensive","sectors_us","equal")))
    altered["prices.csv"]="\n".join(changed[:-1]).encode()
    gap=R["compute"](altered)
    ok("absent final session",gap["scored_accounts"]==2 and gap["accounts"]["cash"]==cases["cash"])
    for key in ("prices.csv","calendar.csv"):
        corrupted=dict(data)
        corrupted[key]+=data[key].splitlines(keepends=True)[-1]
        blocked("duplicate "+key,lambda:R["compute"](corrupted))
    early=dict(data)
    early["calendar.csv"]=data["calendar.csv"].replace(b"2026-11-27,09:30,13:00\n",b"")
    blocked("shortened date lost",lambda:R["compute"](early))
    bad=dict(data)
    raw=json.loads(data["targets.json"])
    raw["index_trend"]["2026-08"]={"NVDA":1}
    raw["ai_growth"]["2026-08"]={"GOOGL":0.6,"SPY":0.6}
    raw["defensive"]["2026-08"]={"XLB":True}
    del raw["sectors_us"]["2026-09"]
    bad["targets.json"]=json.dumps(raw).encode()
    invalid=R["compute"](bad)
    ok("malformed weights withheld",invalid["scored_accounts"]==8 and invalid["accounts"]["spy"]==cases["spy"])
    future=dict(data)
    future["prices.csv"]=data["prices.csv"].replace(b"2026-11-30,100,200,",b"2026-11-30,100,400,")
    revised=R["compute"](future)["accounts"]["ai_growth"]["5"]
    ok("no backward effect",revised["months"][:3]==item["months"][:3] and
       revised["events"][:-1]==item["events"][:-1] and revised["final"]!=item["final"])
    ok("remove best month",revised["strongest_month"]=="2026-11" and
       revised["gain_without_strongest"]==item["gain"] and revised["months_above_or_equal_4000"]==1)
    with localcontext() as ctx:
        ctx.prec=64
        book=R["Ledger"](5)
        book.buy("first",{"SPY":D("0.00062499")})
        ok("under floor",not book.events)
        book.buy("first",{"SPY":D("0.000625")})
        ok("exact floor",book.events[0]["gross"]==25)
        ok("forced small closure",book.sell("next",{})==1 and not book.held and book.pending>0)
        book=R["Ledger"](5)
        book.cash=D(20)
        book.held={"SPY":D(80)}
        book.buy("first",{"GOOGL":D("0.5"),"NVDA":D("0.5")})
        ok("small scaled demand",book.cash==0 and len(book.events)==2 and
           all(e["gross"]<10 and e["fee"]>1 for e in book.events))
        book=R["Ledger"](5)
        book.cash=D(0)
        book.held={"SPY":D("0.50")}
        blocked("sale cost without cash",lambda:book.sell("first",{}))
        book=R["Ledger"](5)
        book.held={"SPY":D(100)}
        book.cash=D(0)
        ok("excess below minimum",book.sell("first",{"SPY":D("0.75001")})==0)
        ok("sell exactly 25",book.sell("first",{"SPY":D("0.75")})==1 and
           book.held["SPY"]==75 and book.pending==D("23.9875") and book.cash==0 and
           book.events[0]["full_closure"] is False)
    return dict(verified=True,synthetic=True,checks=len(items),synthetic_accounts=16,
                synthetic_months=64,observed_accounts_scored=0,orders=0)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
