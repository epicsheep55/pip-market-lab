"""Independent, offline analysis. Run with Python 3.12 -B -I -S."""
import csv
import hashlib
import io
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal as D, getcontext
from pathlib import Path

if sys.version_info[:2] != (3,12) or not sys.dont_write_bytecode or not __debug__:
    raise SystemExit("Use Python 3.12 -B without optimization.")
getcontext().prec = 68
HERE = Path(__file__).resolve().parent
MONTH = "../../teams/monthly_test/"
REGISTER = "../../teams/december_three/Register.csv"
LOCK = HERE / "Lock.json"
REPORT = HERE / "Calculation.json"
FILES = ["Protocol.md", "replay.py", "../Plan.md", REGISTER] + [
    MONTH + name for name in ("Plan.md", "Evidence.md", "Factors.csv", "Yields.csv",
                              "Settlement.csv", "Months.csv", "cash_dates/Coverage.csv",
                              "cash_dates/Action.csv", "Freeze.json", "Receipt.json")]
YEARS = range(2016, 2026)
START, BILL, GATE = D(40000), D(4000), D(80000)
RATES = {"standard":D("0.0005"), "high":D("0.002")}
ZERO = D(0)
TINY = D("1e-50")
dt = date.fromisoformat

def sha(path):
    return hashlib.sha256((HERE/path).read_bytes()).hexdigest()

def iso():
    return datetime.now(timezone.utc).isoformat()

def asjson(v):
    return (json.dumps(v, indent=2, ensure_ascii=False, default=str) + "\n").encode()

def read(path):
    with (HERE/path).open(encoding="utf-8-sig",newline="") as stream:
        return list(csv.DictReader(stream))

def cents(amount):
    return format(amount, ".2f")

def close(a,b):
    assert abs(a-b) < TINY, (a,b)

def inputs():
    archive = json.loads((HERE/MONTH/"Receipt.json").read_bytes())["files"]
    frozen = json.loads((HERE/MONTH/"Freeze.json").read_bytes())["files"]
    for p in FILES:
        if p.startswith(MONTH) and p != MONTH+"Receipt.json":
            assert sha(p) == archive[p[len(MONTH):]], p
    assert sha(REGISTER) == frozen["../december_three/Register.csv"]
    roster = {}
    for r in read(REGISTER):
        y, k, t = int(r["year"]), int(r["rank"]), r["ticker"]
        if k not in (1,2,3):
            continue
        assert (y,k) not in roster and r["published"] < r["start"] < r["end"]
        roster[y,k] = (t, dt(r["start"]), dt(r["end"]))
    assert set(roster) == {(y,k) for y in YEARS for k in (1,2,3)}
    names = {y: [roster[y,k][0] for k in (1,2,3)] for y in YEARS}
    keys = {(y,t) for y in YEARS for t in names[y]}
    assert len(keys)==30 and sorted(y for y,t in keys if t=="AMD")==[2019,2020]
    f, days, labels = {}, {}, Counter()
    for r in read(MONTH+"Factors.csv"):
        y,t,m,d = int(r["year"]),r["ticker"],int(r["month"]),dt(r["day"])
        assert (y,t) in keys and (y,t,m) not in f
        assert (d.year,d.month)==((y,m) if m else (y-1,12))
        assert days.setdefault((y,m),d)==d
        f[y,t,m] = D(r["price_factor"])
        assert f[y,t,m].is_finite() and f[y,t,m]>0
        labels[r["source"]]+=1
    assert set(f)=={(y,t,m) for y,t in keys for m in range(13)}
    assert labels=={"dated archive":91, "month labels":299}
    for (y,k),(t,d0,d12) in roster.items():
        assert days[y,0]==d0 and days[y,12]==d12 and f[y,t,0]==1
        if y>2016:
            assert days[y,0]==days[y-1,12]
    schedule = defaultdict(set)
    for r in read(MONTH+"Settlement.csv"):
        s = dt(r["sale"])
        if s.month == 12:
            assert s == days[s.year,12] and r["full_exit"]=="1"
            schedule[s.year].add(dt(r["settlement"]))
    assert set(schedule)==set(YEARS)
    settlement={}
    for y, deadlines in schedule.items():
        assert len(deadlines)==1
        d,=deadlines
        assert date(y,12,31)<d<(days[y+1,1] if y<2025 else date(2026,1,31))
        settlement[y]=d
    cash = defaultdict(list)
    seen=set()
    for r in read(MONTH+"Yields.csv"):
        y,t,e,p = int(r["year"]),r["ticker"],dt(r["ex_date"]),dt(r["pay_date"])
        v=D(r["yield_on_entry"])
        assert (y,t) in keys and days[y,0]<e<=days[y,12] and e<=p and v>0
        assert (y,t,e,p) not in seen
        cash[y,t].append((e,p,v))
        seen.add((y,t,e,p))
    actions = [(int(r["year"]),r["ticker"],dt(r["ex_date"]),dt(r["pay_date"]))
               for r in read(MONTH+"cash_dates/Action.csv") if r["pay_date"]]
    assert len(seen)==len(actions)==62 and seen==set(actions)
    covered = {(int(r["year"]),r["ticker"]):int(r["dividend_count"])
               for r in read(MONTH+"cash_dates/Coverage.csv")}
    assert set(covered)==keys and all(len(cash[k])==covered[k] for k in keys)
    return names,f,days,settlement,cash

def fees(gross,n,r):
    return n + gross*r

def notional(slot,r):
    return (slot-1)/(1+r) if slot>=1+25*(1+r) else ZERO

def eligible(purchase,ex,sale):
    return purchase < ex <= sale

def accrued(events, d):
    # Re-sum the lifetime claims. No eligible dollar can migrate into both buckets.
    ready, waiting = ZERO, ZERO
    for ex,pay,amt in events:
        if ex<=d:
            if pay<d:
                ready+=amt
            else:
                waiting+=amt
    return ready, waiting

def release(realized, transfers, maximum, move):
    assert realized>=transfers and maximum>=START
    if not move or (maximum==START and realized<GATE) or realized<=maximum:
        return ZERO,maximum
    amount=min((realized-maximum)*D("0.80"),realized-transfers)
    return amount, realized

def payout(reserved,spent,due):
    assert 0<=spent<=max(ZERO,reserved-START)
    return BILL if due and reserved-spent>=START+BILL else ZERO

def buckets(cost,gross,count,rate,sale):
    # A position is either open net of prospective exit charges or a receivable.
    charges=fees(gross,count,rate)
    proceeds=gross-charges
    assert proceeds>=0
    return (ZERO if sale else proceeds, proceeds if sale else ZERO,
            charges if sale else ZERO, proceeds-cost)

def tests():
    checks=[]
    buy=date(2020,1,31)
    sell=date(2020,12,31)
    for e, expected in [(dt("2020-01-10"),False),(buy,False),(dt("2020-02-01"),True),
                        (sell,True),(dt("2021-01-01"),False)]:
        assert eligible(buy,e,sell)==expected
    checks.append("Five entitlement boundaries including purchase and sale day")
    jan=dt("2021-01-05")
    items=[(sell,sell,D(10)),(sell,jan,D(20)),(sell,dt("2021-02-10"),D(30))]
    assert accrued(items,buy)==(0,0) and accrued(items,sell)==(0,60)
    assert accrued(items,jan)==(10,50)
    assert accrued(items,dt("2021-01-31"))==(30,30)
    assert accrued(items,dt("2021-02-11"))==(60,0)
    assert release(D(79989)+accrued(items,jan)[0],ZERO,START,True)==(0,START)
    checks.append("Same-day and late dividends cannot influence fixed January allocation")
    t,h=ZERO,START
    for value,expected in [(79999,0),(80000,32000),(60000,0),(79999,0),(80000,0),
                           (90000,8000),(95000,4000),(94000,0),(95000,0),(97500,2000)]:
        amount,h=release(D(value),t,h,True)
        assert amount==expected
        t+=amount
    assert (t,h)==(46000,97500)
    assert release(D(99000),t,h,False)==(0,h)
    assert release(D(90000),D(89999),START,True)==(1,90000)
    checks.append("Catch-up on doubling, no second transfer on recovery and no excess transfer")
    assert payout(START+3999,ZERO,True)==0 and payout(START+BILL,ZERO,False)==0
    assert payout(START+BILL,ZERO,True)==BILL and payout(START+BILL,BILL,True)==0
    assert payout(START+BILL*5,BILL,True)==BILL
    checks.append("Full bills only with no catch-up, no spending from protected cash")
    for rate in RATES.values():
        least=D(1)+D(25)*(1+rate)
        assert notional(least,rate)==25 and notional(least-D(".00001"),rate)==0
        n=notional(D(100),rate)
        close(n+fees(n,1,rate),D(100))
        prior=buckets(D(100),n,1,rate,False)
        later=buckets(D(100),n,1,rate,True)
        assert prior[0]==later[1] and prior[1]==prior[2]==later[0]==0
        assert later[2]==fees(n,1,rate) and prior[3]==later[3]
        close(prior[3],-2*fees(n,1,rate))
    checks.append("Minimum notional, both charges and no double deduction on sale")
    cash,contributed,spent=D(53000),D(48000),ZERO
    for due in (False,True,True,True):
        spent+=payout(contributed,spent,due)
        assert cash+(contributed-spent)+spent==101000 and contributed-spent>=START
    assert spent==8000
    checks.append("Payment conservation across a missed third bill")
    return checks

def case(source,cost,omit,path,control=False):
    names,f,days,settle,yields=source
    rate=RATES[cost]
    tag={"omit":omit,"cost":cost,"path":path}
    events=[]
    records=[]
    transfers=[]
    realized_pnl=D(0)
    moved=spent=ZERO
    highwater=START
    previous=START
    for y in range(2016,2027):
        # December same-close comparator permits immediate use of a pending sale.
        allocation = (days[2016,0] if y==2016 else
                      days[y-1,12] if control else settle[y-1])
        available, outstanding=accrued(events,allocation)
        realized=START+realized_pnl+available
        shifted,highwater=release(realized,moved,highwater,path!="Reinvest")
        pre=realized-moved
        moved+=shifted
        capital=realized-moved
        assert capital>=0
        transfers.append({**tag,"year":y,"allocation":allocation,"realized":realized,
                          "before_transfer":pre,"claims":outstanding,"transfer":shifted,
                          "transfers":moved,"maximum":highwater,"growth":capital,
                          "protected":min(START,moved),"core":moved-spent,
                          "surplus":max(ZERO,moved-spent-START),"spent":spent,
                          "net":realized+outstanding-spent})
        if y==2026:
            close(realized+outstanding,previous)
            break
        m0=0 if control else 1
        entry=days[y,m0]
        assert (entry==allocation if control else allocation<entry)
        slot=capital/3
        ticket=notional(slot,rate)
        active=[t for t in names[y] if t!=omit and ticket>0]
        n=len(active)
        basis=n*slot
        buyfees=fees(n*ticket,n,rate)
        close(n*ticket+buyfees,basis)
        for t in active:
            for ex,pay,dist in yields[y,t]:
                if eligible(entry,ex,days[y,12]):
                    events.append((ex,pay,dist*ticket/f[y,t,m0]))
        for m in range(1,13):
            d=days[y,m]
            paid,claims=accrued(events,d)
            assert paid>=available
            cash=START+realized_pnl+paid-moved-basis
            if abs(cash)<TINY:
                cash=ZERO
            assert cash>=0
            gross=sum((ticket*f[y,t,m]/f[y,t,m0] for t in active),ZERO)
            opened,pending,exitfee,trade_delta=buckets(basis,gross,n,rate,m==12)
            neutral=START+realized_pnl+paid+claims+trade_delta
            due=path=="Spend" and y>=2021
            paid_out=payout(moved,spent,due)
            spent+=paid_out
            core=moved-spent
            protected=min(START,moved)
            assert core>=protected
            growth=cash+opened+pending+claims
            net=growth+core
            close(net+spent,neutral)
            if m==1:
                close(trade_delta,-buyfees-fees(gross,n,rate) if not control else trade_delta)
            records.append({**tag,"day":d,"cash":cash,"open_net":opened,"pending":pending,
                            "claims":claims,"growth":growth,"core":core,"protected":protected,
                            "surplus":core-protected,"transfer":shifted if m==1 else ZERO,
                            "transfers":moved,"bill":paid_out,"spent":spent,"due":int(due),
                            "miss":int(due and paid_out==0),"net":net,"neutral":neutral,
                            "gain":neutral-previous,"fees":(buyfees if m==1 else ZERO)+exitfee,
                            "dividends_paid":paid,"purchases":n if m==1 else 0,
                            "sales":n if m==12 else 0})
            previous=neutral
        realized_pnl+=trade_delta
    assert len(events)==(62 if control else 60)
    assert len(records)==120
    assert sum(r["sales"] for r in records)==(30 if omit=="none" else 28)
    return records,transfers

def stats(rows):
    initial=rows[0]["neutral"]-rows[0]["gain"]
    peak,peakday=initial,("2015-12-31" if rows[0]["day"].year==2016 else "2016-12-30")
    worst_dd,from_day,to_day=ZERO,None,None
    for row in rows:
        if row["neutral"]>peak:
            peak,peakday=row["neutral"],row["day"]
        dd=(peak-row["neutral"])/peak
        if dd>worst_dd:
            worst_dd,from_day,to_day=dd,peakday,row["day"]
    negative=[r for r in rows if r["gain"]<0]
    low=min(negative,key=lambda r:r["gain"]) if negative else None
    gain=sum((r["gain"] for r in rows),ZERO)
    close(initial+gain,rows[-1]["neutral"])
    return {"months":len(rows),"end":cents(rows[-1]["net"]),
            "gain":cents(gain),"average_gain":cents(gain/len(rows)),
            "positive":sum(r["gain"]>0 for r in rows),"negative":len(negative),
            "hits":sum(r["gain"]>=BILL for r in rows),
            "first_loss":negative[0]["day"] if negative else None,
            "first_loss_amount":cents(negative[0]["gain"]) if negative else None,
            "worst_loss":low["day"] if low else None,
            "worst_loss_amount":cents(low["gain"]) if low else None,
            "drawdown_pct":format(100*worst_dd,".9f"),
            "peak":from_day,"trough":to_day}

def summarize(rows,steps):
    last=rows[-1]
    terminal=steps[-1]
    first=next((r for r in steps if r["transfer"]>0),None)
    first_miss=next((r["day"] for r in rows if r["miss"]),None)
    first_bill=next((r["day"] for r in rows if r["bill"]),None)
    saved=rows[59]["net"]
    gains=last["neutral"]-saved
    paid=sum(r["bill"] for r in rows)
    close(paid,last["spent"])
    close(gains-paid,last["net"]-saved)
    close(sum(r["transfer"] for r in steps),terminal["transfers"])
    return {"first12":stats(rows[:12]),"first16":stats(rows[:16]),"last108":stats(rows[12:]),
            "all":stats(rows),"year5":cents(saved),"year8":cents(rows[95]["net"]),
            "final_24_gain":cents(last["neutral"]-rows[95]["neutral"]),
            "first_transfer":first["allocation"] if first else None,
            "first_amount":cents(first["transfer"]) if first else None,
            "first_doubling":next((q["allocation"] for q in steps if q["realized"]>=GATE),None),
            "first_protected_40k":next((q["allocation"] for q in steps if q["protected"]==START),None),
            "first_520k":next((q["day"] for q in rows if q["net"]>=520000),None),
            "first_bill":first_bill,"first_miss":first_miss,"bills_paid":int(paid/BILL),
            "bills_missed":sum(r["miss"] for r in rows),"paid":cents(paid),
            "spending_period_gain":cents(gains),"change_from_year5":cents(gains-paid),
            "fees":cents(sum(r["fees"] for r in rows)),"sales":sum(r["sales"] for r in rows),
            "year_end":{k:cents(last[k]) for k in ("net","growth","cash","claims","pending","core",
                                                  "transfers","protected","surplus","neutral")},
            "settled":{"day":terminal["allocation"],**{k:cents(terminal[k]) for k in
                         ("net","growth","claims","transfer","transfers","core","protected","surplus")}}}

def tocsv(rows):
    out=io.StringIO()
    writer=csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k:format(v,".12f") if isinstance(v,D) else v for k,v in row.items()})
    return out.getvalue().encode()

def run():
    source=inputs()
    baseline={(r["cost"],r["omit"],dt(r["day"])):r for r in read(MONTH+"Months.csv")
              if r["policy"]=="keep"}
    assert len(baseline)==480
    months,dates=[],[]
    summary={}
    controls={}
    for omit in ("none","AMD"):
        for cost in RATES:
            control,_=case(source,cost,omit,"Reinvest",True)
            for m in control:
                old=baseline[cost,omit,m["day"]]
                for mine,theirs in [("net","net"),("cash","cash"),("gain","gain"),
                                    ("pending","receivable"),("claims","claims"),("fees","fees")]:
                    assert abs(m[mine]-D(old[theirs]))<D("0.000000001"),(m["day"],mine,m[mine],old[theirs])
            controls[f"{omit}/{cost}"]=cents(control[-1]["net"])
            for path in ("Reinvest","Save","Spend"):
                series,timeline=case(source,cost,omit,path)
                summary[f"{omit}/{cost}/{path}"]=summarize(series,timeline)
                months.extend(series)
                dates.extend(timeline)
                if path=="Save":
                    saved,locked=series,timeline
                if path=="Spend":
                    for s,p in zip(saved,series,strict=True):
                        for field in ("neutral","growth","transfers","fees","gain","claims","pending","cash"):
                            close(s[field],p[field])
                        close(s["net"],p["net"]+p["spent"])
                    for s,p in zip(locked,timeline,strict=True):
                        for field in ("transfer","realized","growth","claims"):
                            close(s[field],p[field])
                    assert sum(m["due"] for m in series)==60
    return {"Summary.json":asjson({"same_close":controls,"accounts":summary}),
            "Monthly.csv":tocsv(months),"Allocations.csv":tocsv(dates)}

def main():
    mode=sys.argv[1] if len(sys.argv)==2 else "verify"
    checks=tests()
    hashes={p:sha(p) for p in FILES}
    if mode=="lock":
        assert not LOCK.exists() and not REPORT.exists()
        inputs()
        with LOCK.open("xb") as stream:
            stream.write(asjson({"utc":iso(),"python":sys.version.split()[0],"invented_tests":checks,"files":hashes}))
        print("Frozen before scoring",sha(LOCK),len(checks),"synthetic groups.")
        return
    assert mode in ("score","verify")
    lock=json.loads(LOCK.read_bytes())
    assert lock["files"]==hashes and lock["invented_tests"]==checks
    products=run()
    if mode=="score":
        assert not REPORT.exists()
        for name,raw in products.items():
            with (HERE/name).open("xb") as stream:
                stream.write(raw)
        with REPORT.open("xb") as stream:
            stream.write(asjson({"utc":iso(),"python":sys.version.split()[0],"lock":sha(LOCK),
                                "files":{name:sha(name) for name in products}}))
    result=json.loads(REPORT.read_bytes())
    assert result["lock"]==sha(LOCK)
    for name,raw in products.items():
        assert raw==(HERE/name).read_bytes() and result["files"][name]==sha(name)
    print("Matched 1,440 account months, 132 allocation/settlement rows, 480 earlier months x 6 fields.")
    print("Independent output digest",sha(REPORT))

if __name__=="__main__":
    main()
