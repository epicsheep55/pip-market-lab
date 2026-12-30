"""PIP-306 nominal dollar simulation. Only local documents, no network or account access."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import sys
from collections import namedtuple
from datetime import date
from decimal import Decimal as D, getcontext, ROUND_FLOOR, ROUND_CEILING
from pathlib import Path

getcontext().prec = 52
ROOT = Path(__file__).resolve().parent
IN_FILES = [
    "Plan.md", "Protocol.json", "Supplement.md", "Addition.json", "Factors.json",
    "../fx_translation/Derived.csv", "../fx_translation/Marks.csv", "../fx_translation/Receipt.json",
    "../profitable_companies/Matched.json", "../profitable_companies/breadth/Result.json",
    "../profitable_companies/independent/Drawdown.json", "../profitable_companies/Spending.json",
    "../actual_funds/Results.json", "replay.py"
]
ONE, TENK, SEED, BILL, HALF_BP = D(1), D(10000), D(40000), D(4000), D("0.00005")
Cost = namedtuple("Cost", "fixed side drag wire haircut")
COST = {
    "free": Cost(*map(D, ("0","0","0","0","0"))),
    "base": Cost(*map(D, ("1","0.0005","0","5","0.005"))),
    "adverse": Cost(*map(D, ("1","0.002","0.005","15","0.01")))
}
TICKERS = ("IJS","IJR")
DATES = [f"{year}-{m:02}" for year in range(2016,2026) for m in range(1,13)]


def digest(file):
    return hashlib.sha256((ROOT/file).read_bytes()).hexdigest()


def read(file):
    return json.loads((ROOT/file).read_text(encoding="utf-8-sig"))


def money(n):
    return float(round(n,2))


def percentage(n):
    return float(round(100*n,6))


def rates(records):
    return [D(r)/TENK for r in records]


def calendar():
    base = "../fx_translation/"
    for filename in ("Derived.csv", "Marks.csv"):
        assert digest(base+filename) == read(base+"Receipt.json")["sha256"][filename]
    with (ROOT/base/"Derived.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    fx = {x["date"]: D(x["ils_per_usd"]) for x in rows}
    assert len(fx) == len(rows) == 187 and all(r>0 for r in fx.values())
    stamps = {}
    with (ROOT/base/"Marks.csv").open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row["month"] in DATES:
                stamps.setdefault(row["month"], set()).add(row["date"])
    assert sorted(stamps)==DATES and all(len(s)==1 for s in stamps.values())
    months = [next(iter(stamps[d])) for d in DATES]
    assert [d[:7] for d in months]==DATES and all(date.fromisoformat(d).day>=26 for d in months)
    assert all(d in fx for d in months)
    return months, [fx[d] for d in months], BILL*fx["2015-12-31"]


def enter(cash,c):
    return (cash-c.fixed)/(ONE+c.side)


def settle(exposure,c):
    return exposure*(ONE-c.side)-c.fixed


def gross(payment,c,transfer):
    return (c.wire+payment/(1-c.haircut)) if transfer and payment else payment


def net_delivery(p,c,transfer):
    return (p-c.wire)*(ONE-c.haircut) if p and transfer else p


def grow(xs,c):
    return math.prod(r*(ONE-c.drag) for r in xs)


def worth(xs,c,seed=SEED):
    return settle(enter(seed,c)*grow(xs,c),c)


def reserve(exposure,c,payment):
    """Return month count, remaining exposure, and cash. No sale when zero eligible."""
    liquid=settle(exposure,c)
    avail=liquid-SEED-c.fixed
    count=max(0,min(12,int(avail/payment))) if payment else 0
    cash=count*payment
    sold=(cash+c.fixed)/(ONE-c.side) if count else D(0)
    left=exposure-sold
    net=settle(left,c)
    assert abs(net+cash+c.fixed*bool(count)-liquid) < D("1e-32")
    assert not count or net >= SEED-D("1e-32")
    assert count==12 or avail < (count+1)*payment
    assert left>=0
    return count,left,cash


def valid_all(capital,payment,xs,c,transfer,restore):
    """Force every bill. Refuse when even one year or terminal check breaks."""
    x=(capital+c.fixed)/(ONE-c.side)
    draw=(12*gross(payment,c,transfer)+c.fixed)/(ONE-c.side) if payment else D(0)
    for r in xs:
        x-=draw
        if settle(x,c)<SEED:
            return False
        x*=r*(ONE-c.drag)
        if settle(x,c)<SEED:
            return False
    return (not restore) or settle(x,c)>=capital


def boundary(capital,xs,c,transfer,restore,vary_capital):
    def ok(n):
        if vary_capital:
            return valid_all(n,BILL,xs,c,transfer,restore)
        return valid_all(capital,n,xs,c,transfer,restore)
    lo=D(0)
    if vary_capital:
        hi=SEED
        while not ok(hi):
            hi*=2
            if hi>D(10)**12:
                return None
    else:
        if not ok(lo):
            return None
        hi=capital
        assert not ok(hi)
    for _ in range(105):
        mid=(lo+hi)/2
        if ok(mid)==vary_capital:
            hi=mid
        else:
            lo=mid
    supported=hi if vary_capital else lo
    n=supported.quantize(D("0.01"),rounding=ROUND_CEILING if vary_capital else ROUND_FLOOR)
    assert ok(n)
    assert not ok(n+(-1 if vary_capital else 1)*D("0.01"))
    return float(n)


def thresholds(start,save,spend,c,transfer):
    data={}
    for keep in (False,True):
        key="recover" if keep else "floor"
        reserve0=boundary(start,spend,c,transfer,keep,True)
        budget=boundary(start,spend,c,transfer,keep,False)
        data[key+"_minimum_start"]=reserve0
        data[key+"_monthly_max"]=budget
        if reserve0 is not None:
            invested=(D(str(reserve0))+c.fixed)/(ONE-c.side)
            required=invested/grow(save,c)*(ONE+c.side)+c.fixed
            data[key+"_required_original"]=money(required)
            data[key+"_required_annual_net_pct"]=percentage((D(str(reserve0))/SEED)**(ONE/len(save))-1)
    return data


def replay(save,spend,c,transfer=False,year=2016,months=None,quarter=None):
    # The saved portfolio continues without a second entry or an actual full liquidation.
    x=enter(SEED,c)*grow(save,c)
    start=settle(x,c)
    need=gross(BILL,c,transfer)
    plan=[]
    queue=[]
    marks=[]
    q1=None
    costs=D(0)
    for i,r in enumerate(spend):
        opening=settle(x,c)
        count,x,cash=reserve(x,c,need)
        costs+=c.fixed*bool(count)+((cash+c.fixed)/(1-c.side))*c.side*bool(count)
        reset=settle(x,c)
        marks.append(reset)
        for j in range(12):
            p=need if j<count else D(0)
            cash-=p
            assert cash>=-D("1e-33")
            received=net_delivery(p,c,transfer)
            assert abs(received-(BILL if p else 0))<D("1e-32")
            queue.append(dict(
                date=months[12*i+j] if months else f"{year+i}-{j+1:02}",
                funded=int(p>0),sent=money(p),net=money(received),reserve_left=money(cash)))
            if quarter and year+i==2020 and j==2:
                q1=dict(net_invested=money(settle(x*quarter,c)),remaining_cash=money(cash),
                        total=money(settle(x*quarter,c)+cash),year_open=money(opening))
        assert abs(cash)<D("1e-32")
        x*=r*(1-c.drag)
        finish=settle(x,c)
        marks.append(finish)
        plan.append(dict(year=year+i,begin=money(opening),paid=count,
                         set_aside=money(count*need),net_after_sale=money(reset),close=money(finish)))
    paid=sum(y["paid"] for y in plan)
    withdrawals=need*paid
    misses=[b["date"] for b in queue if not b["funded"]]
    assert len(misses)+paid==12*len(spend)
    assert sum(x["funded"] for x in queue)==paid
    result=dict(saved=money(start),bills=paid,by_year=[y["paid"] for y in plan],
                full_years=sum(y["paid"]==12 for y in plan),first_miss=misses[0][:7] if misses else None,
                paid=money(paid*BILL),outflow=money(withdrawals),transfer_cost=money(withdrawals-paid*BILL),
                sale_cost=money(costs),end=money(finish),low_invested=money(min(marks)),
                lowest_december=min(y["close"] for y in plan),floor_broken=min(marks)<SEED,
                lower_decembers=[z["year"] for z in plan if z["close"]<start],
                earlier_wealth_used=money(max(start-finish,0)),gain=money(finish+withdrawals-start),
                restored=finish>=start,passed=not misses and min(marks)>=SEED and finish>=start)
    if q1 is not None: result["march2020"]=q1
    return result,plan,queue


def intervals(save,spend,c,transfer,removed=None):
    # Exact conservative enclosure under independent annual rounding. Branch instead of
    # assuming that more investment growth always gives higher ending wealth after a sale.
    low,high=[worth([r+sign*HALF_BP if i!=removed else ONE for i,r in enumerate(save)],c)
              for sign in (-1,1)]
    paths=[((),low,high)]
    need=gross(BILL,c,transfer)
    for r in spend:
        carry=[]
        for paid,lo,hi in paths:
            for n in range(13):
                a=max(lo,SEED+c.fixed+n*need) if n else lo
                b=min(hi,SEED+c.fixed+(n+1)*need) if n<12 else hi
                if a>b or (a==b and n<12 and a>=SEED+c.fixed+(n+1)*need):
                    continue
                def apply(cash,factor):
                    return (cash+c.fixed-n*need-c.fixed*bool(n))*factor*(ONE-c.drag)-c.fixed
                carry.append((paid+(n,),apply(a,r-HALF_BP),apply(b,r+HALF_BP)))
        paths=carry
        assert paths
    return dict(saved=[money(low),money(high)],bills=sorted(set(sum(p[0]) for p in paths)),
                possible=[list(p[0]) for p in paths],
                end=[money(min(x[1] for x in paths)),money(max(x[2] for x in paths))])


def translation(counts,c,fx,target,make_whole):
    gross_bill=gross(BILL,c,True) if make_whole else BILL
    net=net_delivery(gross_bill,c,True)
    values=[net*r for i,r in enumerate(fx) if i%12<counts[i//12]]
    assert len(values)==sum(counts)
    return dict(ils=money(sum(values)),paid_count=len(values),net_usd_per_bill=money(net),
                gross_usd_per_bill=money(gross_bill),met=sum(q>=target for q in values),
                low=money(min(values)),high=money(max(values)),
                paid_month_shortfall=money(sum(max(target-q,0) for q in values)),
                net_gap_paid=money(len(values)*target-sum(values)),net_gap_all=money(len(fx)*target-sum(values)))


def source_check(data,xs):
    assert len(xs)==25
    assert data["annual_2016_2025"][:5]==data["cross_2016_2020"]
    gaps={}
    for year,checks in data["cagr_5_10"].items():
        k=int(year)-2000
        for n,ctrl in zip((5,10),rates(checks),strict=True):
            block=xs[k-n:k]
            def annual(d):
                return math.prod(i+d for i in block)**(ONE/n)
            gap=(annual(0)-ctrl)*TENK
            assert annual(-HALF_BP)<=ctrl+HALF_BP and annual(HALF_BP)>=ctrl-HALF_BP
            gaps[f"{year}_{n}y"]=float(round(gap,6))
    h1=D(data["june2026"])/TENK
    seq=rates(data["monthly_first_half2026"])
    assert len(seq)==6 and math.prod(x-HALF_BP for x in seq)<=h1+HALF_BP
    assert math.prod(x+HALF_BP for x in seq)>=h1-HALF_BP
    return dict(year_checks_bp=gaps,h1_monthly_discrepancy_bp=float(round((math.prod(seq)-h1)*TENK,6)))


def hold(xs,c):
    values=[SEED]+[worth(xs[:i],c) for i in range(1,26)]
    fresh=[worth([x],c) for x in xs]
    rolling={2001+i:money(worth(xs[i:i+15],c)) for i in range(11)}
    blocks={2001+i:money(worth(xs[i:i+5],c)) for i in range(0,25,5)}
    return dict(year1=money(values[1]),saved=money(values[15]),end=money(values[-1]),
                final_average=money((values[-1]-SEED)/300),year2through25_average=money((values[-1]-values[1])/288),
                first_15_average=money((values[15]-SEED)/180),last_10_continuing_average=money((values[-1]-values[15])/120),
                worst_drawdown_pct=percentage(max(1-v/max(values[:i+1]) for i,v in enumerate(values))),
                best_fresh=[2001+fresh.index(max(fresh)),money(max(fresh))],
                worst_fresh=[2001+fresh.index(min(fresh)),money(min(fresh))],
                fresh_losses=[2001+i for i,v in enumerate(fresh) if v<SEED],
                target_years=[2001+i for i,v in enumerate(fresh) if v>=88000],
                rolling15=rolling,fresh5=blocks,yearly_marks=[money(x) for x in values[1:]],
                fresh_2016=money(worth([xs[15]],c)),fresh_2016_25=money(worth(xs[15:],c)),
                December2025_bounds=[money(worth([v+q*HALF_BP for v in xs],c)) for q in (-1,1)])


def matched(fund,xs,data):
    c=COST["base"]
    x=enter(SEED,c)*grow(xs[15:],c)
    base=settle(x,c)
    half=settle(x*D(data["june2026"])/TENK,c)
    changes=[]
    previous=base
    for rate in rates(data["monthly_first_half2026"]):
        x*=rate
        end=settle(x,c)
        changes.append(money(end-previous))
        previous=end
    a,_,_=replay(xs[15:20],xs[20:],c,year=2021)
    low=intervals(xs[15:20],xs[20:],c,False)
    return dict(December2025=money(base),June2026=money(half),mean126=money((half-SEED)/126),
                mean114=money((half-worth(xs[15:16],c))/114),jan_jun=money(half-base),
                monthly_change=changes,monthly_end_difference=money(previous-half),
                partial_2026_fresh=money(worth([D(data["june2026"])/TENK],c)),
                five_save_five_spend=a,short_bills_range=low["bills"],market_price_5y=money(worth(rates(data["market_2021_2025"]),c)),
                nav_5y=money(worth(xs[20:],c)))


def archives():
    folder="../profitable_companies/"
    output={}
    for k in ("value","mix","drift"):
        row=read(folder+"Matched.json")[k+"/base"]
        check=row["year_segments"][-2]
        assert check["last"]=="202512" and row["to_june"]["months"]==126
        output[k]=[money(row["year_1"]["end"]),money(check["end"]),money(row["to_june"]["end"])]
    output["broader126"]=money(read(folder+"breadth/Result.json")["all/base"]["matched"])
    small=read(folder+"independent/Drawdown.json")["small/180/120/later/value/base"]
    dated=read(folder+"Spending.json")["180/120/later/value/base"]
    assert dated["first_possible"]==2000 and dated["last_possible"]==2001
    assert small["n"]==2 and small["full"]==0 and small["below"]==2
    output["small_2001_derived"]={"bills_outer":[int(2*small["median_paid"]-119),119],
        "month_ceiling_upper":float(D(str(small["max_capacity"])).quantize(D("0.01"),rounding=ROUND_CEILING)),
        "end_below_40000":True}
    for name in ("IVV","SPMO","MTUM"):
        v=read("../actual_funds/Results.json")["outcomes"]["base"][name]
        output[name]={"year1":v["first"],"120":v["at120"],"126":v["at126"],
                      "5_save_5_spend_bills_at_display_precision":v["spending"]["bills"]}
    return output


def tiny(c,price):
    x=enter(D(8),c)
    return dict(immediate_cash=money(settle(x,c)),break_even_pct=percentage(((8+c.fixed)/(1-c.side))/x-1),
                at_close_one_share_estimate=money(D(price)/100*(1+c.side)+c.fixed))


def results():
    inputs=read("Factors.json")
    months,fx,budget=calendar()
    report={"calendar":{"covered":len(months),"first":months[0],"last":months[-1],
                        "illustrative_ils_budget":money(budget)},"archived":archives(),
            "idle_cash":{"original":40000,"ending":40000,"payments":0,"profit":0}}
    cash_rows=[]
    annual=[]
    for fund in TICKERS:
        data=inputs[fund]
        xs=rates(data["annual_2001_2010"]+data["annual_2011_2015"]+data["annual_2016_2025"])
        save,spend=xs[:15],xs[15:]
        deprived=save.copy()
        win=save.index(max(save))
        deprived[win]=ONE
        worst=spend.index(min(spend))
        poor=[spend[worst]]+spend[:worst]+spend[worst+1:]
        r=report[fund]={"controls":source_check(data,xs),"views":matched(fund,xs,data),
                        "removed":2001+win,"moved":2016+worst,"tiny":{},"hold":{},"bills":{}}
        for key,c in COST.items():
            r["tiny"][key]=tiny(c,data["closing_cents_20261224"])
            r["hold"][key]=hold(xs,c)
            for variant,ys,zs in (("recorded",save,spend),("poor_start",save,poor),("zero_best",deprived,spend)):
                for transfer in ([False,True] if key!="free" else [False]):
                    version=f"{key}_{variant}"+("_fx" if transfer else "")
                    factual=variant=="recorded"
                    march=D(data["march2020"])/TENK if factual and key=="base" else None
                    out,plan,bills=replay(ys,zs,c,transfer,months=months if factual else None,quarter=march)
                    out["rounding"]=intervals(ys,zs,c,transfer,win if variant=="zero_best" else None)
                    assert out["by_year"] in out["rounding"]["possible"]
                    out["limits"]=thresholds(worth(ys,c),ys,zs,c,transfer)
                    if factual and key!="free":
                        out["ils"]=[translation(p,c,fx,budget,transfer) for p in out["rounding"]["possible"]]
                    r["bills"][version]=out
                    if factual:
                        for j,b in enumerate(bills):
                            ils=net_delivery(gross(BILL,c,True) if transfer else BILL,c,key!="free")*fx[j]*b["funded"]
                            cash_rows.append({"fund":fund,"case":version,**b,
                                              "optional_ils":money(ils),"met_ils":int(ils>=budget)})
                    for line in plan:
                        annual.append({"fund":fund,"case":version,**line})
    a,b=report["IJS"],report["IJR"]
    report["compare"]={}
    for case,c in COST.items():
        u,v=a["hold"][case],b["hold"][case]
        report["compare"][case]=dict(value_wins_15=sum(u["rolling15"][y]>v["rolling15"][y] for y in u["rolling15"]),
            value_wins_5=sum(u["fresh5"][y]>v["fresh5"][y] for y in u["fresh5"]),
            advantage_15=round(u["saved"]-v["saved"],2),
            advantage_fresh10=round(u["fresh_2016_25"]-v["fresh_2016_25"],2),
            advantage_hold25=round(u["end"]-v["end"],2))
    name="base_recorded"
    sa,sb=a["bills"][name],b["bills"][name]
    report["relative_pass"]=all(report["compare"][k]["advantage_15"]>0 and
        report["compare"][k]["advantage_fresh10"]>0 for k in ("base","adverse")) and sa["bills"]>sb["bills"] and sa["end"]>=sb["end"]
    report["household_pass"]={t:all(report[t]["bills"][case]["passed"] for case in
       ("base_recorded","adverse_recorded","base_poor_start","adverse_poor_start")) for t in TICKERS}
    return report,cash_rows,annual


def sheet(lines):
    s=io.StringIO(newline="")
    f=csv.DictWriter(s,fieldnames=list(lines[0]),lineterminator="\n")
    f.writeheader()
    f.writerows(lines)
    return s.getvalue()


def encoded(x):
    return json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False)+"\n"


def write_checked(filename,content,publish=False):
    target=ROOT/filename
    blob=content.encode("utf-8")
    if target.exists():
        assert target.read_bytes()==blob, f"Evidence mismatch in {filename}. Preserve the earlier file."
    elif publish:
        with target.open("xb") as stream: stream.write(blob)
    else:
        raise FileNotFoundError(filename)


def run():
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
    assert read("Protocol.json")["sha256"].lower()==digest("Plan.md")
    assert read("Addition.json")["sha256"].lower()==digest("Supplement.md")
    assert read("Inputs.json")["hashes"]=={k:digest(k) for k in IN_FILES}
    report,monthly,annual=results()
    assert len(monthly)==1200 and len(annual)==300
    for dest,content in [("Results.json",encoded(report)),("Payments.csv",sheet(monthly)),("Years.csv",sheet(annual))]:
        write_checked(dest,content,sys.argv[1:]==["publish"])
    print("Replayed 50 annual fund returns, 30 ten-year schedules, 1,200 recorded-order month rows.")
    print("All primary output bytes match." if not sys.argv[1:] else "Initial evidence written.")


if __name__=="__main__":
    run()
