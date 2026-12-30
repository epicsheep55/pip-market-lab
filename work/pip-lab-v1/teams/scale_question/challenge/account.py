"""PIP-197 critic. One purchase at a time, same fixed calendar at every size."""
from fractions import Fraction
from pathlib import Path
import math
import runpy

HERE=Path(__file__).resolve().parent
src=runpy.run_path(str(HERE/"bars.py"))
require,CASES,RATES,WINDOWS,pre=(src[x] for x in ("require","CASES","RATES","WINDOWS","pre"))


def cash_bound(changes,dates,account,fee):
    start,p,ceiling=account
    require(all(type(x) is int and x>=0 for x in (start,p,ceiling,fee)) and p>0 and
            len(dates)==len(changes) and all(x<y for x,y in zip(dates,dates[1:])),"cash inputs")
    required=p+2*fee
    cash=peak=start
    first,affordable=None,True
    minimum_start=worst_draw=0
    marginal=None
    for i,(x,d) in enumerate(zip(changes,dates,strict=True)):
        limit=min(ceiling,cash//10)
        minimum_start=max(minimum_start,10*required-(cash-start))
        slack=limit-required
        if marginal is None or slack<marginal:
            marginal=slack
        if slack<0 and affordable:
            first=dict(decision=d,cash_before=cash,limit=limit,required=required,closed=i)
            affordable=False
        # Continue the arithmetic ledger only, never use later receipts to clear a failure.
        cash-=p+fee
        cash+=p+x+fee
        peak=max(peak,cash)
        worst_draw=max(worst_draw,peak-cash)
    if required>ceiling and dates:
        minimum_start=None
    require(affordable==(minimum_start is not None and start>=minimum_start),"prefix funding condition")
    return dict(budget_end=cash if affordable else None,first_failure=first,
                minimum_opening_cash=minimum_start,smallest_budget_margin=marginal,
                arithmetic_draw=worst_draw)


def select(changes,labels,mode):
    require(len(changes)==len(labels)>0 and mode in ("all","sale","month","literal"),"omission mode")
    winner=None
    omitted=0
    if mode=="sale":
        best=max(changes)
        if best>0:
            winner=changes.index(best)
            omitted=best
    if mode in ("month","literal"):
        monthly={}
        for amount,label in zip(changes,labels,strict=True):
            monthly[label]=monthly.get(label,0)+amount
        t=max(monthly,key=monthly.get)
        if monthly[t]>0 or mode=="literal":
            winner=t
            omitted=monthly[t]
    keep=[i for i in range(len(changes)) if
          winner is None or (i if mode=="sale" else labels[i])!=winner]
    return keep,omitted,winner


def evaluate(changes,dates,labels,account,fee,sol,mode):
    keep,omitted,winner=select(changes,labels,mode)
    partial=[changes[i] for i in keep]
    total=sum(partial)
    require(total==sum(changes)-omitted,"omission arithmetic")
    budget=cash_bound(partial,[dates[i] for i in keep],account,fee)
    if mode=="sale" and winner is not None:
        winner=dates[winner]
    return dict(**budget,net=total,n=len(keep),removed=omitted,removed_key=winner,
                enough_sales=len(keep)>=100,beats_cash=total>0,beats_sol=total>sol,
                beats_both_funded=budget["budget_end"] is not None and total>max(0,sol))


def months(trades,labels,changes,account,fee):
    start,p,_=account
    debit=p+fee
    opening=cash=start
    states=[]
    compounded=Fraction(1)
    for label in labels:
        buy=[i for i,t in enumerate(trades) if t["buy_month"]==label]
        sale=[i for i,t in enumerate(trades) if t["sale_month"]==label]
        carry=[t["symbol"] for t in trades if t["buy_month"]<=label<t["sale_month"]]
        require(len(carry)<=1,"two lots carried")
        debits=len(buy)*debit
        credits=sum(debit+changes[i] for i in sale)
        net=sum(changes[i] for i in sale)
        cash+=credits-debits
        committed=debit*len(carry)
        end=opening+net
        require(opening>0 and end==cash+committed,"month accounting")
        compounded*=Fraction(end,opening)
        states.append(dict(month=label,opening=opening,n=len(sale),purchases=len(buy),net=net,end=end,
                           cash_end=cash,open_cost=committed,open_symbol=carry[0] if carry else None,
                           debits=debits,credits=credits,above_one=100*net>opening,
                           exactly_one=100*net==opening,above_fixed=100*net>start,
                           exactly_fixed=100*net==start,at_least_ten_thousand=net>=10000000000,
                           return_pct=100*net/opening))
        opening=end
    require(opening==start+sum(changes)==cash and compounded==Fraction(opening,start),"endpoint identity")
    return states


def path(window,case,rate,original):
    trades=original["sales"]
    account=CASES[case]
    start,p,ceiling=account
    q,fee=RATES[rate]
    n=len(trades)
    dates=[t["decision"] for t in trades]
    labels=[t["sale_month"] for t in trades]
    prices=[float.fromhex(t["ratio_hex"]) for t in trades]
    base=[pre(p,q,r) for r in prices]
    changes=[v-2*fee for v in base]
    sol=pre(p,q,float.fromhex(original["sol_ratio_hex"]))-2*fee
    sole_budget=cash_bound([sol],[0],account,fee)
    require(sole_budget["budget_end"]==start+sol,"unaffordable passive")
    gross=sum(pre(p,0,r) for r in prices)
    net=sum(changes)
    fixed=2*n*fee
    adjustments={mode:evaluate(changes,dates,labels,account,fee,sol,mode)
                 for mode in ("all","sale","month","literal")}
    rows=months(trades,WINDOWS[window],changes,account,fee)
    count=lambda k:sum(x[k] for x in rows)
    debits,credits=count("debits"),count("credits")
    require(debits==n*(p+fee) and credits==sum(p+x-fee for x in base) and
            credits-debits==net==sum(base)-fixed,"credits")
    full=adjustments["all"]
    funded=full["budget_end"] is not None
    initial_caps_admit=p<=620000 and p+2*fee<=820000
    require(initial_caps_admit==(case!="scaled"),"original caps")
    above=count("above_one")
    eq=count("exactly_one")
    total_1pct=Fraction(101,100)**6
    denom=total_1pct.denominator
    expected_change=start*(total_1pct-1)
    flat_target=Fraction(6*start,100)
    account_result=dict(window=window,case=case,rate=rate,n=n,start=start,principal=p,ceiling=ceiling,
             original_limits_allowed=initial_caps_admit,gross=gross,proportional_only=sum(base),fixed_only=gross-fixed,
             fixed_cost=fixed,proportional_cost=gross-sum(base),net=net,sol=sol,sol_budget_end=sole_budget["budget_end"],
             debits=debits,credits=credits,wins=sum(v>0 for v in changes),stops=original["stops"],
             draw=full["arithmetic_draw"],budget_end=full["budget_end"],
             first_block=None if funded else full["first_failure"]["decision"],
             above_one=above,exactly_one=eq,above_fixed=count("above_fixed"),exactly_fixed=count("exactly_fixed"),
             positive_months=sum(x["net"]>0 for x in rows),negative_months=sum(x["net"]<0 for x in rows),
             flat_months=sum(x["net"]==0 for x in rows),at_least_ten_thousand=count("at_least_ten_thousand"),
             every_month_at_least_one=funded and above+eq==6,
             net_pct=100*net/start,constant_month_pct=100*math.expm1(math.log1p(net/start)/6),
             meets_growth_target=funded and (start+net)*denom>=start*total_1pct.numerator,
             meets_fixed_target=funded and net>=flat_target,
             fixed_six_month_target_microdollars=str(flat_target),
             compound_six_month_target_microdollars=str(expected_change),
             monthly=rows,omissions=adjustments)
    for mode in ("month","sale"):
        entry=adjustments[mode]
        account_result["best_"+mode]=entry["removed"]
        account_result["no_"+mode+"_net"]=entry["net"]
        account_result["no_"+mode+"_n"]=entry["n"]
    return account_result


def scaling(paths):
    output={}
    for w in WINDOWS:
        for rate,(_,f) in RATES.items():
            a,b,c=(paths["|".join((w,k,rate))] for k in ("small","idle","scaled"))
            for key in ("net","gross","debits","credits","sol","wins","stops","best_sale","best_month"):
                require(a[key]==b[key],"cash changed full-calendar arithmetic")
            gap=c["net"]-5000*a["net"]
            benefit=(5000-1)*2*a["n"]*f
            residue=c["proportional_only"]-5000*a["proportional_only"]
            require(gap==benefit+residue,"scale identity")
            output[w+"|"+rate]=dict(same_62c_net=a["net"],scaled_net=c["net"],
                    mechanical_multiple=5000*a["net"],unchanged_fixed_charge_effect=benefit,
                    per_sale_flooring_and_float_residue=residue,net_difference=gap,
                    same_62c_small_pct=a["net_pct"],same_62c_large_pct=b["net_pct"],scaled_pct=c["net_pct"])
    return output


def prior_checks(paths):
    phase=src["csv_rows"](src["STABILITY"]/"Monthly.csv")
    fields={"opening":"settled_at_start","n":"sales","net":"net","end":"settled_at_end",
            "debits":"entry_debits","credits":"sale_credits","cash_end":"free_cash_end",
            "open_cost":"cost_still_open","purchases":"purchases"}
    count=0
    for old in phase:
        path=paths["|".join((old["window"],"small",old["scenario"]))]
        row,=[r for r in path["monthly"] if r["month"]==old["sale_month"]]
        require(all(row[k]==int(old[v]) for k,v in fields.items()),"PIP-191 monthly discrepancy")
        count+=len(fields)
    require(len(phase)==24,"PIP-191 months")
    old_grid=src["csv_rows"](src["PRICE"]/"Grid.csv")
    count_grid=0
    for k,r in paths.items():
        if r["case"]!="small":
            continue
        q,f=RATES[r["rate"]]
        match,=[x for x in old_grid if x["key"]=="majors|11|"+r["window"] and
                int(x["bp"])==q//100 and int(x["f"])==f]
        for name in ("n","wins","net","sol","debits","credits"):
            require(r[name]==int(match[name]),"PIP-190 "+name)
            count_grid+=1
        require(r["budget_end"]==(int(match["funded_cash"]) if match["funded_cash"] else None),"PIP-190 funded")
        count_grid+=1
    return dict(matched_month_amounts=count,matched_grid_fields=count_grid)
