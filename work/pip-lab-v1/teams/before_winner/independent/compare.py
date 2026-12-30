"""Crosscheck independent calculations against the lead's read-only tables.

This program does not load or invoke the lead's code. Calculations use the
reviewer's separately typed input, including the prior-year filing.
"""
import csv
from hashlib import sha256
from pathlib import Path
import json
from collections import defaultdict
from reproduce import (D, L, L24, R, K, H, P, BASE, Q, UNIVERSE, CASH, winner, second, others,
                       simulate, annual, paths, avg, fiscal, native, favorable_annual)
from limits import table, cap, envelope
from screen import ranking, groups, records, conflict, screen

LEAD=BASE.parent
fees=[0,10,50]
tolerance=Q(1,2000000)
counts=defaultdict(int)
extremes=defaultdict(lambda:Q(0))
files={}
comparisons=defaultdict(int)
annual_map={"equal":"all","exclude_first_winner":"ex_best","cash":"cash","hindsight:NVDY_to_TSLY":"oracle"}
label_map={"equal":"basket","exclude_first_winner":"without_winner"}
source_tables={}


def file(name):
    b=(LEAD/name).read_bytes()
    files[name]=sha256(b).hexdigest()
    return b.decode("utf-8-sig")


def rows(name,keys):
    stream=csv.DictReader(file(name).splitlines())
    found={}
    for row in stream:
        idx=tuple(row[k] for k in keys)
        assert idx not in found,(name,idx)
        found[idx]=row
    counts[name]=len(found)
    source_tables[name]=found
    return name


def validate(name, actual, expected, ctx=""):
    if isinstance(expected,dict):
        for k,v in expected.items():
            validate(name,actual[k],v,ctx+"/"+str(k))
        return
    if isinstance(expected,(list,tuple)):
        assert len(expected)==len(actual)
        for i,v in enumerate(expected):
            validate(name,actual[i],v,ctx+"/"+str(i))
        return
    if isinstance(expected,bool) or isinstance(expected,str) or expected is None:
        if expected is None:
            ok=actual is None or actual==""
        elif isinstance(expected,bool):
            ok=actual is expected or actual==str(expected)
        else:
            ok=actual==expected
        assert ok,(name,ctx,actual,expected)
    else:
        diff=abs(Q(actual)-Q(expected))
        assert diff<=tolerance,(name,ctx,actual,expected,float(diff))
        extremes[name]=max(extremes[name],diff)
    comparisons[name]+=1


def row(name,idx,**expected):
    key=tuple(map(str,idx))
    actual=source_tables[name].pop(key)
    validate(name,actual,expected,str(idx))


def check_inputs():
    for year,data in [(2024,L24),(2025,L)]:
        f=rows(f"Levels{year}.csv",["date"])
        for t in range(len(data[winner])):
            row(f,[D[t]],**{s:v[t] for s,v in data.items()})
    f=rows("Sources.csv",["opening_ticker"])
    g=rows("returns/Returns.csv",["ticker"])
    h=rows("opening/Roster.csv",["ticker"])
    i=rows("Signal.csv",["ticker"])
    for s,underlying,inception,dist,sec in records:
        a,b=R[s]
        row(f,[s],fy2024_ticker=s,fy2025_ticker="XYZY" if s=="SQY" else s,
            fy24_annual_nav_pct=(a-1)*100,fy25_annual_nav_pct=(b-1)*100)
        row(g,[s],nav24=(a-1)*100,nav25=(b-1)*100,market24="",market25="")
        row(h,[s],underlying=underlying,inception=inception,known_by_prior_close="yes")
        row(i,[s],distribution_pct=None if dist in ["-","absent"] else Q(dist),
            sec_yield_pct=None if sec in ["-","absent"] else Q(sec))
    f=rows("Reconciliation.csv",["ticker","year"])
    for s in UNIVERSE:
        for year,begin in ((2024,0),(2025,12)):
            a,b=L[s][begin],L[s][begin+12]
            r=R[s][year-2024]-1
            ratio=Q(b,a)-1
            low,high=(b-H)/(a+H)-1,(b+H)/(a-H)-1
            row(f,[s,year],nav_pct=r*100,level_start=a,level_end=b,ratio_pct=ratio*100,
                low_pct=low*100,high_pct=high*100,gap_bps=(ratio-r)*10000,rounding_consistent=True)


def ann_row(z):
    return dict(m12=z["end12"],m24=z["end24"],first_gain=z["gain1"],second_gain=z["gain2"],
                total_gain=z["total"],first_mean=z["gain1"]/12,second_mean=z["gain2"]/12,
                total_mean=z["total"]/24,hit_first=z["meets_first"],hit_second=z["meets_second"],
                hit_total=z["meets_total"])


def interval_summary(marks, a,b):
    seq=[marks[i]-marks[i-1] for i in range(a+1,b+1)]
    return dict(first_end=D[a+1],last_end=D[b],final=marks[b],net=sum(seq),mean=avg(seq),
                hits=sum(v>=P for v in seq),losses=sum(v<0 for v in seq),
                worst_date=D[a+1+seq.index(min(seq))],worst=min(seq),
                best_date=D[a+1+seq.index(max(seq))],best=max(seq))


def pay_summary(r):
    out={}
    for n in [12,16,24]:
        left=r["marks"][1:n+1]
        pays=r["payments"][:n]
        end=left[-1]
        total=sum(pays)
        out[f"m{n}"]=dict(paid=total,missed=n*P-total,ending=end,full=pays.count(P),monthly_avg=avg(pays),
                           profit=total+end-K,total_value=total+end,principal_gap=max(0,K-end),
                           months_below=sum(x<K for x in left),min_value=min(left),
                           first_short=next((D[i] for i,x in enumerate(pays,1) if x<P),None),
                           exhausted=next((D[i] for i,x in enumerate(left,1) if x==0),None))
    out["year_two"]=dict(paid=sum(r["payments"][12:]),full=r["payments"][12:].count(P))
    return out


def chart_summary(test):
    marks=test["marks"]
    rec={k:interval_summary(marks,*ij) for k,ij in
        {"first":(0,12),"next":(12,24),"terminal":(0,24),"months13_16":(12,16),
         "months17_24":(16,24),"post_filing":(15,24)}.items()}
    dd=test["full"]["drawdown_pct"]
    rec.update(m16=marks[16],max_drawdown=dict(pct=dd[1],date=dd[0] if dd[1] else None))
    return rec


def check_values(bp):
    f=Q(bp,10000)
    a=annual(f)
    b=paths(f)
    hold=b["buy_hold"]
    labels={**{k:hold[t] for k,t in label_map.items()},**{s:hold[s] for s in [*UNIVERSE,CASH]},
            "basket_then_filed_winner":b["switch"]["switches"][winner],
            "cash_then_filed_winner":b["switch"]["cash_to_winner"]}
    all_annual={**a["single"],**{k:a[t] for k,t in annual_map.items()}}
    ann_out={}
    for label,x in all_annual.items():
        out=ann_row(x)
        row("Annual.csv",[bp,label],**out)
        ann_out[label]=dict(bps_side=bp,choice=label,**out)
    oracle=ann_out.pop("hindsight:NVDY_to_TSLY")
    best_other=max(a["single"][s]["gain1"] for s in others)
    first_gain=a["single"][winner]["gain1"]
    optimistic=favorable_annual()
    annual_stats=dict(annual_rows=ann_out,perfect_annual_switch=oracle,first_winner=winner,
        second_rate_winner=second,best_held=a["best"]["total"],second_dollar_winner=a["best"]["gain2"],
        required_weight_winner_pct=100*a["winner_weights"]["gain1"]["raw_required"],
        required_weight_even_with_best_other_pct=100*(12*P-best_other)/(first_gain-best_other),
        any_fixed_mix_both_annual_targets_ruled_out=True,any_fixed_mix_24_month_total_ruled_out=True,
        rounding_favorable_best_second_gain=optimistic["gain2"][0]*(1-f)**2,
        rounding_favorable_best_final=(K+optimistic["total"][0])*(1-f)**2,
        hit_counts={label:len(a["targets_or_losses"][key]) for label,key in
            [("hit_first","meets_first"),("hit_second","meets_second"),("hit_total","meets_total")]},
        losing_names={label:sorted(a["losses"][key]) for label,key in
            [("first_gain","gain1"),("second_gain","gain2"),("total_gain","total")]},
        first_year_winner_gain_in_basket=first_gain/16,
        first_year_winner_pct_of_basket_gain=100*first_gain/16/a["all"]["gain1"],
        second_year_open_required_for_winner=12*P/(R[winner][1]-1))

    lookup={}
    for delta in [-H,H]:
        single=table(f,delta,24)
        for label,names in [("equal",UNIVERSE),("exclude_first_winner",others)]:
            single[label]=[avg(single[s][t] for s in names) for t in range(24)]
        lookup[delta]={s:[K]+v for s,v in single.items()}
    months={}
    for label,test in labels.items():
        marks=test["marks"]
        months[label]=chart_summary(test)
        for t in range(1,25):
            d=marks[t]-marks[t-1]
            bounds={}
            if label in lookup[-H]:
                lo=lookup[-H][label][t]-lookup[H][label][t-1]
                hi=lookup[H][label][t]-lookup[-H][label][t-1]
                bounds=dict(conservative_delta_low=lo,conservative_delta_high=hi,
                            loss_or_hit_uncertain=(lo<=0<=hi or lo<=P<=hi) if label!=CASH else "")
            row("Months.csv",[bp,label,D[t]],mark=marks[t],change=d,hit=d>=P,loss=d<0,**bounds)
    sw=b["switch"]["switches"]
    for s in UNIVERSE:
        info=sw[s]
        alt=simulate(f,[],switch=s)
        row("DelayedChoices.csv",[bp,s],before=info["marks"][15],
            retained_in_choice=hold[s]["marks"][15]/16,estimated_cost=info["conversion_mark_drag"],
            nine_month_gain=info["last9"]["net"],nine_month_hit=info["last9"]["net"]>=P*9,
            year_two_gain=info["full"]["fiscal"]["gain2"],final=info["marks"][24],
            from_cash_gain=alt["last9"]["net"],chosen_on_2025_01_31=(s==winner))
    order=b["switch"]["ranking"]
    switch=dict(as_filed_winner=winner,before=sw[winner]["marks"][15],from_basket_rank=order.index(winner)+1,
            difference_from_hold=sw[winner]["marks"][24]-hold["basket"]["marks"][24],
            best_in_hindsight=order[0],best_final=sw[order[0]]["marks"][24],worst_in_hindsight=order[-1],
            worst_final=sw[order[-1]]["marks"][24],nine_month_hits=sum(v["last9"]["net"]>=P*9 for v in sw.values()))
    withdrawals={}
    for key,modes in b["withdraw"].items():
        label="equal" if key=="basket" else key
        withdrawals[label]={}
        for mode,z in modes.items():
            keep=mode=="surplus"
            for t,paid in enumerate(z["payments"],1):
                end=z["marks"][t]
                row("Withdrawals.csv",[bp,label,keep,D[t]],before=end+paid,paid=paid,missed=P-paid,
                    remaining=end,remaining_pct=100*end/hold[key]["marks"][t],below_open=end<K)
            withdrawals[label]["surplus" if keep else "draw"]=pay_summary(z)
    return dict(annual=annual_stats,months=months,switch=switch,withdrawals=withdrawals)


def check_limits(bp):
    out=[]
    for shift in [Q(0),H]:
        favorable=bool(shift)
        B=table(Q(bp,10000),shift,24)
        ontime=envelope(B,K,False)
        early=envelope(B,K,True)
        for t in range(1,25):
            _,s,_,_=ontime["assignments"][t-1]
            _,r,when,_=early["assignments"][t-1]
            now=B[s][t-1]
            peak=B[r][D.index(when)-1]
            row("Tranches.csv",[bp,favorable,D[t]],best_on_date=s,best_on_date_value=now,
                best_to_date=r,best_to_date_when=when,best_to_date_value=peak,
                initial_for_4000_on_date=K*P/now,initial_for_4000_with_early_sale=K*P/peak,
                initial_for_terminal_principal_with_early_sale=K*K/peak)
        for n in [12,16,24]:
            short={s:z[:n] for s,z in B.items()}
            mix=[avg(short[s][i] for s in UNIVERSE) for i in range(n)]
            for floor in (K,Q(0)):
                for early in [False,True]:
                    e=envelope(short,floor,early)
                    timing="early" if early else "due"
                    required=e["original_dollars_required_at_4000"]
                    vals=dict(monthly_ceiling=e["max_payment"],initial_for_4000=required,
                              shortfall_initial=required-K,excludes_4000=not e["payment_4000_feasible"],
                              basket_constant=cap(mix,floor),first_winner_constant=cap(short[winner],floor))
                    row("PaymentLimits.csv",[bp,favorable,n,f"{int(floor)}.000000",timing],**vals)
                    if bp==0 and favorable and early:
                        out.append(dict(**vals,bps_side=bp,favorable=True,horizon=n,terminal_dollars=floor,timing=timing))
    return out


def check_screens(bp):
    rows_out=[]
    for label,names in groups.items():
        s=screen(names,bp)
        for t in range(1,25):
            row("PayoutMonths.csv",[bp,label,D[t]],mark=s["mark_path"][t],change=s["changes"][t-1])
        rec=dict(**ann_row(s["annual"]),names=" ".join(names),m16=s["mark_path"][16],
                 headline_rate_pct=s["headline"],naive_annual_amount=s["naive_amount"],
                 first_losing_months=s["loss_counts"][0],second_losing_months=s["loss_counts"][1],
                 first_hit_months=s["hit_counts"][0],second_hit_months=s["hit_counts"][1],
                 worst_month=s["worst"][0],worst_change=s["worst"][1],
                 best_month=s["best"][0],best_change=s["best"][1],
                 max_drawdown_pct=s["drawdown"][1],trough_date=s["drawdown"][0],
                 peak_date=s["high"],minimum_date=s["low"])
        row("PayoutScreen.csv",[bp,label],**rec)
        rows_out.append(dict(bps_side=bp,choice=label,**rec))
    return rows_out


def main():
    check_inputs()
    for name,key in {
        "Annual.csv":"bps_side choice",
        "Months.csv":"bps_side choice date",
        "Withdrawals.csv":"bps_side choice only_surplus date",
        "DelayedChoices.csv":"bps_side choice",
        "PayoutScreen.csv":"bps_side choice",
        "PayoutMonths.csv":"bps_side group date",
        "Tranches.csv":"bps_side favorable date",
        "PaymentLimits.csv":"bps_side favorable horizon terminal_dollars timing"}.items():
        rows(name,key.split())
    results={str(bp):check_values(bp) for bp in fees}
    limits=[r for bp in fees for r in check_limits(bp)]
    screens={bp:check_screens(bp) for bp in fees}
    assert not any(source_tables.values())
    details=json.loads(file("AllCases.json"),parse_float=Q)
    validate("AllCases.json",details,results)
    s=json.loads(file("Summary.json"),parse_float=Q)
    base=results["10"]
    a=base["annual"]
    endpoints=["equal","exclude_first_winner",winner]
    diff=conflict()
    orig=a["annual_rows"]["equal"]
    alt=fiscal(orig["m12"]+diff["year_one_change"],orig["m24"]+diff["final_change"])
    small=annual(0)["small_fractional"]
    raw=favorable_annual()
    verify=dict(task="PIP-285",retrospective=True,start=D[0],end=D[-1],usd=K,goal_monthly_usd=P,
               cost_bps_each_side=10,original_tickers=sorted(UNIVERSE),known_example_before_testing=winner,
               coverage=dict(instruments=16,annual_nav_returns=32,market_returns_available=0,chart_levels=400,
                   matching_prior_report_levels=208,unpriced_chart_levels=0,month_end_intervals=24,partial_months=0,
                   annual_ratios_consistent_with_rounding=32,basket_uncertain_gain_or_loss_counts=0,
                   hypothetical_opening_sleeves=16,priced_broker_round_trips=0,completed_trades_verified=0,
                   live_authority=False,historical_nav_marks_only=True,quoted_fills_available=0,
                   largest_abs_chart_vs_annual_gap_bps=max(abs(Q(L[t][i+12],L[t][i])-R[t][i//12])*10000
                        for t in UNIVERSE for i in [0,12])),
               audited_nav_endpoints={k:a["annual_rows"][k] for k in endpoints+[CASH]},
               winner_concentration_pct=a["required_weight_winner_pct"],
               minimum_concentration_even_with_best_other_pct=a["required_weight_even_with_best_other_pct"],
               single_name_hits=a["hit_counts"],single_name_losers=a["losing_names"],
               hindsight_switch=a["perfect_annual_switch"],
               zero_fee_optimistic_fixed_hold_upper=dict(second_year_gain=raw["gain2"][0],final=K+raw["total"][0]),
               chart_paths={k:base["months"][k] for k in endpoints+["basket_then_filed_winner","cash_then_filed_winner"]},
               adaptive=base["switch"],hypothetical_sales=base["withdrawals"],
               payout_rate_screen=dict(rank_order=ranking,unranked=sorted(set(UNIVERSE)-set(ranking)),initial_winner_rank=4,base=screens[10]),
               later_nfly_conflict=dict(original_pct=diff["source"],alternate_pct=diff["alternate"],
                    first_shift=diff["year_one_change"],final_shift=diff["final_change"],winner_unchanged=True,
                    changed_row=ann_row(alt)),
               best_case_early_sales_zero_fee_optimistic_rounding=limits,
               fee_sensitivity={k:{n:v["annual"]["annual_rows"][n] for n in endpoints} for k,v in results.items()},
               eight_usd_fractional_frictionless=dict(per_sleeve=Q(1,2),m12=small[0],m24=small[1],access_confirmed=False))
    validate("Summary.json",s,verify)
    for key,hash_value in s["evidence_hashes"].items():
        assert sha256((LEAD/key).read_bytes()).hexdigest()==hash_value,key
    for line in (LEAD/"Freeze.txt").read_text(encoding="utf-8-sig").splitlines():
        _,hexval,key=line.split()
        assert sha256((LEAD/key).read_bytes()).hexdigest()==hexval.lower(),key
    audited=[f for f in files if f not in ["Levels2024.csv","Levels2025.csv","Sources.csv","Signal.csv",
                                           "opening/Roster.csv","returns/Returns.csv"]]
    check=dict(status="match",tolerance=tolerance,output_files=audited,lead_hashes=files,
               scalar_comparisons=dict(comparisons),rows=dict(counts),
               output_csv_rows=sum(counts[k] for k in audited if k.endswith(".csv")),
               max_abs_difference=dict(extremes),
               hashes={n:sha256((BASE/n).read_bytes()).hexdigest() for n in
                    ["Filed.txt","FY24.txt","Signal.txt","reproduce.py","limits.py","screen.py","compare.py"]})
    print("Compared",len(audited),"lead outputs and",sum(comparisons.values()),"fields including source checks.")
    print(dict(counts),check["output_csv_rows"])
    print("Largest difference",float(max(extremes.values())))
    (BASE/"Match.json").write_text(json.dumps(native(check),indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
