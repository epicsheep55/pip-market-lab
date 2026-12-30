"""PIP-130 offline continuation, Python 3.12 -B."""
import csv, io, hashlib, json, sys
from decimal import Decimal as D, getcontext, ROUND_HALF_UP
from pathlib import Path
getcontext().prec=40
BASE=Path(__file__).resolve().parent
OLD="../article_extension/"
NAMES=("SNDK","WDC","MU")
DATES=("2025-12-31","2026-01-30","2026-02-27","2026-03-31","2026-04-30","2026-05-29",
       "2026-06-30","2026-07-31","2026-08-31","2026-09-30","2026-10-30","2026-11-30")
RATES={"standard":D(".0005"),"higher":D(".002")}
INITIAL=D(40000)
BUDGET=INITIAL/3
EXPECTED={(d,t) for d in DATES[7:] for t in NAMES}

def need(ok,why):
    if not ok:
        raise ValueError(why)

def rows(file):
    with (BASE/file).open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))

def digest(file):
    return hashlib.sha256((BASE/file).read_bytes()).hexdigest()

def show(v,n=2):
    return "" if v is None else str(D(v).quantize(D(1).scaleb(-n),rounding=ROUND_HALF_UP))

def locks():
    need(sys.version_info[:2]==(3,12),"Python 3.12 required")
    for f in ("Freeze.json","ScoreLock.json"):
        for r in json.loads((BASE/f).read_text(encoding="utf-8-sig"))["inputs"]:
            need(digest(r["file"].replace(chr(92),"/"))==r["sha256"].lower(),r["file"])

def mapped(data):
    m={}
    for r in data:
        key=r["session"],r["ticker"]
        need(key in EXPECTED and key not in m and r["source"].startswith("https://"),str(key))
        if r["close"]:
            p=D(r["close"])
            need(p.is_finite() and p>0,"Invalid close")
            m[key]=p
    return m

def fund(r,t):
    qty,usd=D(r[t+"_units"]),D(r[t+"_USD"])
    p=D(show(usd/qty))
    limit=D(".54" if r["fund"].startswith("Gotham") else ".50")
    need(qty>0 and p>0 and abs(qty*p-usd)<=limit,r["session"]+" "+t)
    return p

def checked(lead,other):
    prices={}
    for r in rows(OLD+"Funds.csv"):
        for t in NAMES:
            key=r["session"],t
            p=fund(r,t)
            need(key not in prices or prices[key]==p,"Entry conflict")
            prices[key]=p
    need(set(prices)=={(d,t) for d in DATES[:7] for t in NAMES},"Old coverage")
    funds={(r["session"],t):fund(r,t) for r in rows("Funds.csv") for t in NAMES}
    a,b=mapped(lead),mapped(other)
    missing={}
    for key in sorted(EXPECTED):
        d,t=key
        if key not in a or key not in b:
            missing[key]="Missing price or outside corroboration"
            continue
        if d!=DATES[-1] and a[key]!=funds.get(key):
            missing[key]="Unconfirmed fund valuation"
            continue
        factor=8 if t=="SNDK" and d==DATES[-1] else 1
        pp=max(100*factor*abs(a[key]-b[key])/prices[s,t] for s in [DATES[0],DATES[6]])
        if a[key]!=b[key]:
            missing[key]="Gap above 0.25pp" if pp>D(".25") else "Cent conflict under review"
            continue
        prices[key]=a[key]
    return prices,missing

def actions(later):
    ev={(r["ex"],r["ticker"]):(r["pay"],D(r["amount"]),1) for r in rows(OLD+"Dividends.csv")}
    seen=set()
    for r in later:
        k=r["ex"],r["ticker"]
        value=r["pay"],D(r["amount"]),int(r["split"])
        need(k not in seen and (k not in ev or value==ev[k]),"Dividend conflict")
        ev[k]=value
        seen.add(k)
    need(seen=={("2026-07-06","MU"),("2026-09-08","WDC"),("2026-10-14","MU"),
                ("2026-11-20","SNDK")},"Incomplete events")
    need(ev["2026-11-20","SNDK"]==("",D(0),8),"Split basis")
    for (ex,t),(pay,amount,factor) in ev.items():
        if t!="SNDK":
            need(ex<=pay and amount>0 and factor==1,"Invalid dividend")
    return sorted((ex,t,*v) for (ex,t),v in ev.items())

def simulate(prices,ev,start,rate,paid=True):
    buy=(BUDGET-1)/(1+rate)
    need(buy>=25 and (D(8)/3-1)/(1+rate)<25,"Minimum check")
    dates=DATES[start+1:]
    legs={}
    for t in NAMES:
        entry=DATES[start]
        original=buy/prices[entry,t]
        for d in dates:
            qty=original
            cash=pending=D(0)
            for ex,s,pay,amount,split in ev:
                if s!=t or not entry<ex<=d:
                    continue
                qty*=split
                if paid and amount:
                    if pay<=d:
                        cash+=qty*amount
                    else:
                        pending+=qty*amount
            p=prices.get((d,t))
            gross=qty*p if p is not None else None
            fee=gross*rate+1 if gross is not None else None
            net=gross-fee+cash if p is not None else None
            legs[d,t]=dict(units=qty,original=original,cash=cash,pending=pending,buy_fee=BUDGET-buy,
                           gross=gross,sale_fee=fee,net=net)
    marks,changes={DATES[start]:INITIAL},{}
    for j,d in enumerate(dates):
        values=[legs[d,t]["net"] for t in NAMES]
        prev=marks[DATES[start+j]]
        marks[d]=sum(values) if None not in values else None
        changes[d]=marks[d]-prev if None not in (marks[d],prev) else None
    return marks,changes,legs

def summary(marks,changes):
    end=marks[DATES[-1]]
    profit=end-INITIAL if end is not None else None
    hurdle=4000*len(changes)
    s=dict(ending=show(end),gain=show(profit),target=hurdle,
           over_target=show(profit-hurdle) if profit is not None else "",
           return_pct=show(100*profit/INITIAL,4) if profit is not None else "",
           months=len(changes),priced_months=sum(x is not None for x in changes.values()))
    if None in changes.values():
        return s
    peaks={}
    for d,v in marks.items():
        if not peaks or v>marks[peak]:
            peak=d
        peaks[d]=peak
    trough=min(marks,key=lambda d:marks[d]/marks[peaks[d]])
    h=peaks[trough]
    worst=min(changes,key=changes.get)
    s.update(losing=sum(v<0 for v in changes.values()),above_4000=sum(v>=4000 for v in changes.values()),
             worst=worst,worst_change=show(changes[worst]),peak_date=peak,peak_net=show(marks[peak]),
             giveback=show(marks[peak]-end),giveback_pct=show(100*(1-end/marks[peak]),4),
             max_dd_peak=h,max_dd_low=trough,max_dd_usd=show(marks[h]-marks[trough]),
             max_dd_pct=show(100*(1-marks[trough]/marks[h]),4))
    return s

def table(data):
    f=io.StringIO(newline="")
    w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in data for k in r)),lineterminator="\n")
    w.writeheader()
    w.writerows(data)
    return f.getvalue().encode("utf-8")

def build():
    locks()
    prices,gaps=checked(rows("Marks.csv"),rows("crosscheck/Marks.csv"))
    ev=actions(rows("capital/Events.csv"))
    summaries,months,positions,omissions=[],[],[],[]
    for cost,rate in RATES.items():
        for case,start in (("carry",0),("fresh",6)):
            head=dict(cost=cost,case=case)
            marks,changes,legs=simulate(prices,ev,start,rate)
            price_end=simulate(prices,ev,start,rate,False)[0][DATES[-1]]
            last={t:legs[DATES[-1],t] for t in NAMES}
            s=summary(marks,changes)
            june,nov=marks[DATES[6]],marks[DATES[-1]]
            cash=sum(x["cash"] for x in last.values())
            early=0 if start else sum(legs[DATES[6],t]["cash"] for t in NAMES)
            summaries.append(dict(**head,**s,price_only_end=show(price_end),paid_cash=show(cash),
                june_baseline=show(june),latter_change=show(nov-june if nov is not None else None),
                latter_pct=show((nov/june-1)*100,4) if nov is not None else "",latter_paid=show(cash-early)))
            for d,delta in changes.items():
                months.append(dict(**head,session=d,net=show(marks[d]),change=show(delta),
                    cumulative_cash=show(sum(legs[d,t]["cash"] for t in NAMES)),
                    pending_excluded=show(sum(legs[d,t]["pending"] for t in NAMES)),
                    **{t:show(legs[d,t]["net"]) for t in NAMES}))
            for t,r in last.items():
                initial=BUDGET if start else legs[DATES[6],t]["net"]
                net=r["net"]
                positions.append(dict(**head,ticker=t,buy_fee=show(r["buy_fee"]),original_units=show(r["original"],10),
                    final_units=show(r["units"],10),gross=show(r["gross"]),sale_fee=show(r["sale_fee"]),
                    cash=show(r["cash"]),net=show(net),gain=show(net-BUDGET if net is not None else None),
                    june_baseline=show(initial),latter_change=show(net-initial if net is not None else None),
                    latter_pct=show((net/initial-1)*100,4) if net is not None else ""))
                keep=[x["net"] for name,x in last.items() if name!=t]
                left=sum(keep)+BUDGET if None not in keep else None
                omissions.append(dict(**head,idle=t,ending=show(left),
                    gain=show(left-INITIAL if left is not None else None),
                    over_target=show(left-INITIAL-s["target"] if left is not None else None)))
    missing=[dict(session=d,ticker=t,reason=v) for (d,t),v in gaps.items()]
    cover=dict(new_pairs=15,verified=15-len(gaps),unverified=missing,old_pairs=21,
               paper_roundtrips_per_account=3-len([k for k in gaps if k[0]==DATES[-1]]),confirmed_real_trades=0)
    return {"Summary.csv":table(summaries),"Months.csv":table(months),"Positions.csv":table(positions),
            "Omissions.csv":table(omissions),"Coverage.json":(json.dumps(cover,indent=2)+"\n").encode()}

if __name__=="__main__":
    results=build()
    for name,raw in results.items():
        if sys.argv[1:]==["--write"]:
            (BASE/name).write_bytes(raw)
        else:
            need((BASE/name).read_bytes()==raw,name+" differs from reconstruction")
    print(results["Summary.csv"].decode())
