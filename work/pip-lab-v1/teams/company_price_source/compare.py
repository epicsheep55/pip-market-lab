"""PIP-297: compare locally stored aggregate external references. Never accesses network."""
import csv
import json
import importlib.util
from pathlib import Path

HOME=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("audit",HOME/"audit.py")
a=importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
a.fixed(HOME/"Challenge.md","f483e767a2c57b1d064fed80f0a110ac6835bbcee9f14b4edfa8740acbad8020")
a.fixed(HOME/"compare.py")
a.fixed(HOME/"Audit.json","3ec0310ebbc3c6f21feb5526ad4ea6ca3c1e8af3e2f4aa34a92db6c1c97a3e4c")
for file,h in json.loads((HOME/"Audit.json").read_bytes())["outputs"].items():
    a.fixed(HOME/file,h)
names,panels,_=a.pinned()
dates=list(panels)
ends={int(d[:4]):d for d in dates}
def get(file):
    return a.rows(HOME/file)
def ratio(s,start,end):
    return panels[end][s]/panels[start][s]
def status(pp):
    return "close" if abs(pp)<=.10 else "inspect" if abs(pp)<=.50 else "material"

ref={}
for file in ("earlier/comparisons.csv","earlier/Sixth.csv","Published.csv","BoundaryPublic.csv"):
    for r in get(file):
        key=r["ticker"],int(r["year"])
        v=float(r["return_pct"])
        row=(v,v-.005,v+.005,r["url"],"nominal total publication")
        a.ensure(key not in ref or ref[key]==row,"conflicting publications")
        ref[key]=row
for r in get("IssuerGraphs.csv"):
    k=r["ticker"],int(r["year"])
    u,v,e=[float(r[t]) for t in ("start","end","half_unit")]
    ref[k]=(100*(v/u-1),100*((v-e)/(u+e)-1),100*((v+e)/(u-e)-1),r["url"],"issuer chart")
last={}
chipdata=json.loads(a.fixed(HOME/"chips/Comparison_v2.json").read_bytes())
for r in chipdata["tests"]:
    if r["window"] not in ("signal","half","fresh","carry"):
        continue
    last[r["ticker"],r["start"]]=dict(ending=r["end"],price=r["price_factor"],
        adjusted=r["reconstructed_factor"],cash=r["paid_unreinvested_factor"],due=r["receivable_unreinvested_factor"])
for r in get("nonchips/Comparisons.csv"):
    last[r["ticker"],r["start"]]=dict(ending=r["end"],price=float(r["price_factor"]),
        adjusted=float(r["prior_close_factor"]),cash=float(r["price_plus_paid_cash_factor"]),
        due=float(r["due_per_share_usd"]))
a.ensure(len(last)==20,"coverage")
endchecks=[]
for (s,d),r in sorted(last.items()):
    exact=ratio(s,d,r["ending"])
    diff=100*(exact-r["adjusted"])
    endchecks.append(dict(ticker=s,start=d,end=r["ending"],archive_pct=100*(exact-1),
        market_price_pct=100*(r["price"]-1),reconstructed_pct=100*(r["adjusted"]-1),
        difference_pp=diff,status=status(diff)))
    if d=="2025-12-31":
        v=100*(r["adjusted"]-1)
        ref[s,2026]=(v,None,None,"chips/README.md" if s in ("MU","INTC") else "nonchips/README.md",
                     "six months, price with prior-close dividend factor")
    if d>"2025-12-31":
        a.ensure(r["due"]==0,"unpaid ex date")
def check(s,y):
    start,end=ends[y-1],ends[y]
    value=100*(ratio(s,start,end)-1)
    v,lo,hi,url,method=ref[s,y]
    diff=value-v
    return dict(ticker=s,year=y,start=start,end=end,archive_pct=value,external_pct=v,
                difference_pp=diff,threshold=status(diff),source_lower=lo,source_upper=hi,
                inside_display_precision=lo<=value<=hi if lo is not None else "",
                basis=method,source=url)

pairs,slots,edge={},{},[]
for r in get("Slots.csv"):
    s,y=r["ticker"],int(r["selection"])
    one,two=check(s,y-1),check(s,y)
    pairs[s,y-1]=one
    pairs[s,y]=two
    slots[s,y]=dict(selection=y,rank=int(r["rank"]),ticker=s,prior_local=one["archive_pct"],
        prior_public=one["external_pct"],prior_diff_pp=one["difference_pp"],prior_status=one["threshold"],
        forward_local=two["archive_pct"],forward_public=two["external_pct"],forward_diff_pp=two["difference_pp"],
        forward_status=two["threshold"],both_close=one["threshold"]==two["threshold"]=="close")
for r in get("Boundary.csv"):
    y=int(r["selection"])-1
    f,s=check(r["fifth"],y),check(r["sixth"],y)
    edge.append(dict(selection=y+1,fifth=f["ticker"],sixth=s["ticker"],
        sixth_reference_pct=s["external_pct"],sixth_diff_pp=s["difference_pp"],
        fifth_minus_sixth_reference_pp=f["external_pct"]-s["external_pct"],
        conservative_gap_pp=f["source_lower"]-s["source_upper"],
        favorable_gap_pp=f["source_upper"]-s["source_lower"],sixth_url=s["source"]))
a.ensure(len(pairs)==100 and len(slots)==55 and len(edge)==11,"coverage")
a.ensure(all((r["ticker"],int(r["year"])) in pairs for r in get("LargeYears.csv")),"outliers")

# Dated SEC valuations per share, retaining whole-dollar bounds.
marks={}
for r in get("FundMarks.csv"):
    qty,value=int(r["shares"]),int(r["value_usd"])
    m=value/qty
    a.ensure(abs(value-round(m,2)*qty)<=.5001,"reported-dollar check")
    marks[r["ticker"],int(r["year_end"][:4])]=(m,.5/qty)
payments=get("Dividends.csv")
def evaluate(s,d,e,opening,final,error1=0.,error2=0.):
    # D_t = cash per share in end-period split units. For adjusted A_t
    # the deduction on initial basis for prior-close factor is D_t * A0/A_(t−1).
    ex=[(x["ex_date"],x["paid_on"],float(x["cash_usd_per_year_end_share"])) for x in payments
        if s==x["ticker"] and d<x["ex_date"]<=e]
    local=ratio(s,d,e)
    record=dict(ticker=s,start=d,end=e,archive_pct=100*(local-1),dividends=len(ex))
    for kind,lag in (("price",None),("ex_close",0),("prior_close",1)):
        basis=opening
        if lag is not None:
            for day,_,amount in ex:
                basis-=amount*ratio(s,dates[dates.index(day)-lag],d)
        f=final/basis
        record[kind+"_pct"]=100*(f-1)
        record[kind+"_diff_pp"]=100*(local-f)
        if kind=="prior_close":
            if error1 or error2:
                lo=(final-error2)/(basis+error1)
                hi=(final+error2)/(basis-error1)
                record["conditional_lower_pct"]=100*(lo-1)
                record["conditional_upper_pct"]=100*(hi-1)
                record["conditional_inside"]=lo<=local<=hi
            record["threshold"]=status(100*(local-f))
    record["price_factor"]=final/opening
    record["cash_paid_factor"]=sum(amt for day,paid,amt in ex if paid<=e)/opening
    record["cash_due_factor"]=sum(amt for day,paid,amt in ex if paid>e)/opening
    return record
large=[]
prior={(r["ticker"],int(r["year"])):r for r in get("earlier/PriceCheck.csv")}
for r in get("LargeYears.csv"):
    s,y=r["ticker"],int(r["year"])
    if (s,y) in prior:
        q=prior[s,y]
        large.append(dict(ticker=s,year=y,original_pct=q["local_total_pct"],public_price_pct=q["price_pct"],
                  adjusted_pct=q["prior_pct"],difference_pp=q["prior_local_minus_estimate_pp"],
                  inside_mark_bounds=q["prior_inside"],method="earlier/PriceCheck.csv"))
    elif y==2025:
        q=last[s,"2024-12-31"]
        large.append(dict(ticker=s,year=y,original_pct=float(r["change_pct"]),public_price_pct=100*(q["price"]-1),
                  adjusted_pct=100*(q["adjusted"]-1),difference_pp=float(r["change_pct"])-100*(q["adjusted"]-1),
                  inside_mark_bounds="",method="chips/README.md" if s=="MU" else "nonchips/README.md"))
    else:
        start,eo=marks[s,y-1]
        end,ef=marks[s,y]
        multiplier={("TSLA",2020):5,("NVDA",2021):4,("NVDA",2024):10,("AVGO",2024):10}.get((s,y),1)
        q=evaluate(s,ends[y-1],ends[y],start/multiplier,end,eo/multiplier,ef)
        large.append(dict(ticker=s,year=y,original_pct=q["archive_pct"],public_price_pct=q["price_pct"],
                   adjusted_pct=q["prior_close_pct"],difference_pp=q["prior_close_diff_pp"],
                   inside_mark_bounds=q["conditional_inside"],method="FundMarks.csv"))
a.ensure(len(large)==22,"large years")
initial={}
for r in get("SinglePeriods.csv"):
    s,d,e=r["ticker"],r["start"],r["end"]
    op=float(r["starting_dollar_per_final_share_if_dividend"] or 1)
    q=evaluate(s,d,e,op,op*float(r["price_factor"]))
    initial[s]=q
fund=[check("QQQ",y) for y in range(2016,2026)]
a.ensure(len(initial)==6 and len(fund)==10,"extra periods")
# Reprice the 2026 incoming basket on a common budget. Price-only cash excludes dividends.
# Cash treatment applies exit fees to sale proceeds only. No trading costs on idle distributions.
def value(amount,fee,price,cash=0):
    return (amount-1)/(1+fee)*(price*(1-fee)+cash)-1
def reprice(budget,fee,mode,leg):
    total=0.
    for s,r in leg.items():
        if mode=="paid":
            px,c=r["price"],r["cash"]-r["price"]
        elif mode=="paid_by_jan6":
            px,c=r["price"],r["cash"]-r["price"]+r["due"]
        else:
            px,c=r[mode],0.
        total+=value(budget/5,fee,px,c)
    return total
cash_tests=[]
for r in get("Bridge.csv"):
    d="2026-01-02" if r["start"]=="2026-01" else "2026-01-07"
    fee=.0005 if r["cost"]=="standard" else .002
    funds=float(r["after_jan2_sales"])
    incoming={s:q for (s,t),q in last.items() if t==d}
    a.ensure(len(incoming)==5,"incoming")
    row=dict(start=r["start"],cost=r["cost"],baseline=float(r["final_cash"]),funds=funds)
    for mode in ("adjusted","price","paid"):
        row["incoming_"+mode]=reprice(funds,fee,mode,incoming)
    row["incoming_diff"]=row["incoming_adjusted"]-row["baseline"]
    row["fresh_delayed_40000"]=reprice(40000,fee,"adjusted",{s:q for (s,t),q in last.items() if t=="2026-01-07"})
    outgoing={s:dict(price=q["price_factor"],adjusted=1+q["prior_close_pct"]/100,
          cash=q["price_factor"]+q["cash_paid_factor"],due=q["cash_due_factor"])
          for s,q in initial.items() if s!="QQQ"}
    a.ensure(len(outgoing)==5 and {s for s,v in outgoing.items() if v["due"]}=={"WMT"},"opening")
    for mode in ("adjusted","price","paid","paid_by_jan6"):
        row["both_"+mode]=""
        if r["start"]=="2025-03":
            early=reprice(40000,fee,mode,outgoing)
            row["both_"+mode]=reprice(early,fee,mode,incoming)
    cash_tests.append(row)
recorded=[dict(x) for x in slots.values()]
unique=list(pairs.values())
reports={"Adjudication.csv":recorded, "PublicChecks.csv":unique,"Edges.csv":edge,
         "Outliers.csv":large,"FirstLeg.csv":list(initial.values()),"EndpointChecks.csv":endchecks,
         "FundChecks.csv":fund,"Repriced.csv":cash_tests}
summary=dict(annual_and_half_years=len(unique),close=sum(r["threshold"]=="close" for r in unique),
   material=sum(r["threshold"]=="material" for r in unique),inside_annual_display=sum(
      r["inside_display_precision"] is True for r in unique),slots_both_close=sum(x["both_close"] for x in recorded),
   complete_individual_calendar_years=sum(x["year"]<2026 for x in unique),
   positive_edges=sum(r["conservative_gap_pp"]>0 for r in edge),
   latest_max_abs_pp=max(abs(r["difference_pp"]) for r in endchecks),
   largest_outlier_gap_pp=max(abs(float(r["difference_pp"])) for r in large),
   qqq_annual_max_pp=max(abs(x["difference_pp"]) for x in fund))
print(summary)
if __name__=="__main__":
    checks={name:a.record(name,rows) for name,rows in reports.items()}
    print(a.record("Public.json",dict(summary=summary, inputs=a.FILES, outputs=checks)))
