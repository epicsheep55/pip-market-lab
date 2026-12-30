"""Reproduce the released cash, growth, sales and fiscal ledgers and summary checkpoints."""
from calendar import monthrange
from collections import Counter
from hashlib import sha256
from itertools import accumulate
import json
from rebuild import (ROOT,HERE,SEED,FUNDS,TARGET,F,read,load_inputs,dates,factor,growth_paths,
                     cash_replay,payout_series,sell_growth,as_float,HASHES)

cases={"free":(F(0),F(0)), "base":(F(".001"),F(0)), "higher":(F(".005"),F(0)),
       "haircut":(F(".001"),F(".25"))}
marks,events,duplicates=load_inputs()
growth=growth_paths()
summary=json.loads((ROOT/"Summary.json").read_text(encoding="utf-8"))
timelines=[
    ("calendar",s,"2024-12",16) for s in FUNDS]+[
    ("fy25_then_interim",s,"2024-10",18) for s in FUNDS[:3]]+[
    ("match24","NVDY","2023-10",24),("match24","NVDA","2023-10",24),
    ("match25","NVDA","2024-10",12),("broad_fy25","SPYI","2024-05",12)]
highlights=read("filings/highlights.csv")+read("control/highlights.csv")
nav={(r["ticker"],r["end"][:7]):F(r["closing"])/(5 if r["ticker"]=="MSTY" and r["end"]<"2025-12" else 1)
     for r in highlights}
nav.update({("SPYI",r["date"][:7]):F(r["nav"]) for r in read("control/nav.csv")})
nav["NVDY","2023-10"]=F("20.34")
market={(s,d[:7]):p for (s,d),p in marks.items()}
seen=Counter()
errors=[]

def close_date(m):
    return m+"-"+str(monthrange(*map(int,m.split("-")))[1])

def check(section,label,values,**expected):
    for key,val in expected.items():
        seen[section]+=1
        actual=values[key]
        if actual=="": actual=None
        if val is None or isinstance(val,str) or actual is None:
            good=val==actual
        else:
            precision={"growth_pct":5,"gross_per_original_unit":8,"fractional_units_if_permitted":7,
                       "gross_at_8_first_month":4,"gross_at_8_year":4,"price_ceiling_to_cover_january":4,
                       "annual_roc_per_original_unit":8,"pct_paid_roc":4,"mark":2 if section=="growth_summary" else 4,
                       "closing_mark":4,"opening_price":4}.get(key,2)
            good=abs(F(str(actual))-val)<=F(1,2*10**precision)+F(1,10**10)
        if not good:
            errors.append(dict(section=section,where=label,field=key,actual=actual,expected=val))

def ledger(name,keys):
    rows=read(name+".csv")
    data={tuple(r[k] for k in keys):r for r in rows}
    assert len(rows)==len(data)
    return data

cash=ledger("Monthly",["run","scenario","ticker","month"])
reinvestment=ledger("MonthlyGrowth",["run","scenario","ticker","month"])
sales=ledger("MonthlySales",["scenario","floor","month"])
fiscal=ledger("Fiscal",["scenario","ticker","end"])
size=dict(cash=len(cash),growth=len(reinvestment),sales=len(sales),fiscal=len(fiscal))
summary_hash=sha256((ROOT/"Summary.json").read_bytes()).hexdigest()
unused=[]
for name,h in summary["hashes"].items():
    check("hashes",name,{"sha256":h},sha256=sha256((ROOT/name).read_bytes()).hexdigest())
for scenario,(cost,cut) in cases.items():
    for run,s,origin,n in timelines:
        key=run+"_"+s
        opening=(market if run=="calendar" or s=="NVDA" else nav)[s,origin]
        months=dates(origin,n+1)[1:]
        start=months[0]+"-01"
        block=5 if s=="MSTY" else 1
        cash_data=summary["cash"][scenario][key]
        qr=cash_replay(events,s,start,n,opening,None,cost,cut,block)
        q=qr["units"]
        check("cash_summary",key,cash_data,start=close_date(origin), opening_price=opening,shares_at_open=q,
              potential_extra_whole_units_held_back=qr["blocks_skipped_shares"],
              idle=qr["residual"],buy_cost=q*opening*cost)
        gross,claims,_,_=payout_series(events,s,start,n)
        gross=[q*x for x in gross]
        paid=qr["monthly_pay"]
        receipts=qr["monthly_net"]
        marks_seen=[]
        capped=[]
        missing=[]
        for j,m in enumerate(months):
            row=cash.pop((run,scenario,s,m))
            # Existing fiscal controls may intentionally restrict themselves to NAVs.
            if row["mark"] and "NAV" in row["source"]:
                mark=nav[s,m]
            elif row["mark"]:
                mark=market[s,m]
            else:
                mark=None
                if (s,m) in nav or (s,m) in market:
                    unused.append((run,s,m))
            if run=="calendar":
                assert bool(row["mark"])==((s,m) in nav or (s,m) in market), (s,m)
            marks_seen.append(mark)
            units=q*factor(s,close_date(m))/factor(s,start)
            event_count=sum(1 for ex,(_,pay,_) in events[s].items() if ex>=start and pay[:7]==m)
            reserve=sum(receipts[:j+1])-sum(paid[:j+1])
            net_sale=units*mark*(1-cost) if mark else None
            spent=qr["residual"]+net_sale if mark else None
            left=spent+reserve if mark else None
            held=spent+sum(receipts[:j+1]) if mark else None
            with_claims=held+q*claims[j]*(1-cut) if mark else None
            capped.append(left)
            if mark is None: missing.append(m)
            check("cash_rows",(scenario,key,m),row,shares=units,events=event_count,gross=gross[j],
                  received=receipts[j],pending_gross=q*claims[j],draw=paid[j],gap=TARGET-paid[j],
                  carry=reserve,mark=mark,net_if_all_paid_spent=spent,net_after_capped_draws=left,
                  wealth_with_cash_held=held,wealth_if_pending_paid=with_claims)
            if str(j+1) in cash_data["checkpoints"]:
                cp=cash_data["checkpoints"][str(j+1)]
                horizon=j+1
                z= gross[:horizon]
                ss=paid[:horizon]
                check("cash_summary",(scenario,key,m),cp,end=close_date(m),shares=units,gross=sum(z),
                      gross_per_original_unit=sum(z)/q,pending=q*claims[j],net_received=sum(receipts[:horizon]),
                      drawn=sum(ss),carry=reserve,full=ss.count(TARGET),short_of_schedule=TARGET*horizon-sum(ss),
                      first_miss=next((mo for mo,a in zip(months,ss) if a<TARGET),None),
                      gross_without_largest_month=sum(z)-max(z),peak_month=months[z.index(max(z))],
                      peak_cash=max(z),trough_month=months[z.index(min(z))],trough_cash=min(z),
                      first_known_below_40k=next((mo for mo,a in zip(months,capped) if a is not None and a<SEED),None),
                      full_and_marked_above_floor=sum(w==TARGET and a is not None and a>=SEED for w,a in zip(ss,capped)),
                      full_but_unpriced=sum(w==TARGET and a is None for w,a in zip(ss,capped)),
                      marks_missing=len(missing), closing_mark=mark,modeled_exit_cost=units*mark*cost if mark else None,
                      sale_net=net_sale,left_after_all_received_spent=spent,left_after_capped_draws=left,
                      wealth_cash_held=held,pnl_paid_only=held-SEED if mark else None,
                      wealth_if_pending_paid=with_claims,pnl_incl_receivables=with_claims-SEED if mark else None,
                      maximum_terminal_withdrawal_retaining_capital=max(0,held-SEED) if mark else None)
        if cut or key not in summary["reinvest"].get(scenario,{}):
            continue
        levels=[growth[s][m] for m in [origin]+months]
        factor_path=[v/u for u,v in zip(levels,levels[1:])]
        path=[SEED]+[SEED*(1-cost)*v/((1+cost)*levels[0]) for v in levels[1:]]
        changes=[v-u for u,v in zip(path,path[1:])]
        for j,m in enumerate(months):
            row=reinvestment.pop((run,scenario,s,m))
            check("growth_rows",(scenario,key,m),row,growth_pct=(factor_path[j]-1)*100,
                  net_mark=path[j+1],monthly_pnl=changes[j])
        for length,cp in summary["reinvest"][scenario][key].items():
            h=int(length)
            pnl=changes[:h]
            gain=path[h]-SEED
            best=max(factor_path[:h])
            check("growth_summary",(scenario,key,h),cp,mark=path[h],profit=gain,gain_per_month=gain/h,
                  count_4k=sum(v>=TARGET for v in pnl),loss_months=sum(v<0 for v in pnl),
                  worst=min(pnl),worst_month=months[pnl.index(min(pnl))],
                  best=max(pnl),best_month=months[pnl.index(max(pnl))],
                  strongest_return_month=months[factor_path.index(best)],
                  endpoint_if_strongest_return_flat=path[h]/best)
    if cut: continue
    for row in highlights:
        s, end = row["ticker"],row["end"]
        out=fiscal.pop((scenario,s,end))
        q=SEED//(F(row["opening"])*(1+cost))
        received=F(row["paid"])*q
        left=SEED+q*(F(row["closing"])*(1-cost)-F(row["opening"])*(1+cost))
        check("fiscal_rows",(scenario,s,end),out,units_on_report_basis=q,stated_entitlement_usd=received,
              stated_roc_usd=F(row["roc"])*q if row["roc"] else None,modeled_after_all_entitlement_spent=left,
              net_if_stated_entitlement_held=left+received,
              reinvested_estimate=SEED*(1-cost)/(1+cost)*(1+F(row["total_return_pct"])/100))
    for floor in (0,SEED):
        months=dates("2023-11",24)
        levels=[growth["NVDY"][m] for m in ["2023-10"]+months]
        series=sell_growth(levels,months,cost,floor>0)["ledger"]
        for m,p,remaining in series:
            d=sales.pop((scenario,str(float(floor)),m))
            check("sale_rows",(scenario,floor,m),d,net_before=remaining+p,withdrawn=p,
                  gross_sale=p/(1-cost),sale_cost=p*cost/(1-cost),net_left=remaining)
        for length,cp in summary["sales"][scenario][str(floor)].items():
            n=int(length)
            income=[p for m,p,w in series[:n]]
            values=[w for m,p,w in series[:n]]
            check("sale_summary",(scenario,floor,n),cp,full=income.count(TARGET),withdrawn=sum(income),
                  remaining=values[-1],profit=values[-1]+sum(income)-SEED,
                  first_miss=next((m for m,p,w in series[:n] if p<TARGET),None),
                  first_below_40k=next((m for m,p,w in series[:n] if w<SEED),None),
                  lowest=min(values),lowest_month=months[values.index(min(values))])
    annual={"MSTY":F("-41.77"),"NVDY":F("27.91"),"YMAX":F("6.43"),"SPYI":F("16.60")}
    for s,v in annual.items():
        cash_multiplier=SEED*(1-cost)/(1+cost)
        annual_factor=1+v/100
        f16=annual_factor*F("1.0397") if s=="SPYI" else (
            growth[s]["2025-10"]/growth[s]["2024-12"] *
            (1+F(next(r["total_return_pct"] for r in highlights if r["ticker"]==s and r["end"]=="2026-04-30"))/100))
        check("annual",(scenario,s),summary["annual"][scenario][s],calendar_pct=v,
              net12=cash_multiplier*annual_factor,net16=cash_multiplier*f16,
              net16_calendar_then_four_monthly=cash_multiplier*annual_factor*
              growth[s]["2026-04"]/growth[s]["2025-12"])
assert not cash and not sales and not fiscal and not reinvestment
rocs=read("ReturnOfCapital.csv")
for s in FUNDS:
    price=market[s,"2024-12"]
    fraction=F(8)/price*F(1000,1001)
    p,_,_,_=payout_series(events,s,"2025-01-01",16)
    annual_roc=(sum(p[:12]) if s=="MSTY" else F("5.82853057") if s=="SPYI" else
                sum(F(r["roc_per_share"]) for r in rocs if r["ticker"]==s))
    check("feasibility",s,summary["feasibility"][s],whole_shares_at_8=0,
          fractional_units_if_permitted=fraction,gross_at_8_first_month=fraction*p[0],
          gross_at_8_year=fraction*sum(p[:12]),annual_roc_per_original_unit=annual_roc,
          pct_paid_roc=100*annual_roc/sum(p[:12]),
          zero_cost_fractional_cash_january=SEED*p[0]/price,
          zero_cost_fractional_cash_12=SEED*sum(p[:12])/price,
          zero_cost_fractional_cash_16=SEED*sum(p)/price,price_ceiling_to_cover_january=10*p[0])
assert summary["authorization"] is False and summary["actual_trades"]==summary["confirmed_settlements"]==0
check("counts","cash",summary["counts"],monthly_cash_rows=size["cash"],monthly_growth_rows=size["growth"],
      sale_sensitivity_rows=size["sales"],fiscal_rows=size["fiscal"],
      issuer_cash_events_in_calendar_paid=sum(payout_series(events,s,"2025-01-01",16)[2] for s in FUNDS))
report={"summary_sha256":summary_hash,"files":HASHES,
        "rows":size,"comparisons":dict(seen),"total":sum(seen.values()),"discrepancies":errors,
        "available_marks_not_used_outside_primary":sorted(set(unused))}
print(json.dumps({k:report[k] for k in ("rows","comparisons","total","available_marks_not_used_outside_primary")}))
print("Discrepancies",len(errors),json.dumps(errors[:6],default=as_float))
(HERE/"Comparison.json").write_text(json.dumps(report,indent=2,default=as_float)+"\n",encoding="utf-8")
assert not errors
