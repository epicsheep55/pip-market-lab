"""PIP-197 lead calculation. Repeats check saved bytes without replacing any evidence."""
from datetime import datetime, UTC
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tape import (ROOT,OLD,MONTHS,WINDOWS,CASES,RATES,Q,PIN,inputs,load,sha,record,check,csv_body,csv_read,
                  originals,pre_fixed,month)
import checks
import accounts


def sealed(create=False):
    inputs()
    files={p:sha(ROOT/p) for p in ("run.py","tape.py","accounts.py","checks.py","Freeze.json")}
    payload=dict(sha256=files,fixtures=checks.test())
    path=ROOT/"Code.json"
    if create and not path.exists():
        record(path.name,dict(utc=datetime.now(UTC).isoformat(),calculation=payload))
    check(load(path)["calculation"]==payload,"code sealed")
    return sha(path)


def previous(paths,details,statements):
    source=load(MONTHS/"Results.json")
    months=csv_read(MONTHS/"Monthly.csv")
    original=csv_read(OLD/"Grid.csv")
    verified=previous_months=stable=0
    for path,diag in zip(paths,details,strict=True):
        if path["case"]!="small":
            continue
        w,rate=path["window"],path["rate"]
        q,f=RATES[rate]
        prior,=[r for r in original if r["key"]=="majors|11|"+w and (int(r["bp"])*100,int(r["f"]))==(q,f)]
        for now,old in (("n","n"),("net","net"),("sol","sol"),("debits","debits"),("credits","credits"),
                        ("wins","wins"),("budget_end","funded_cash"),("first_block","first_block"),("best_sale","best"),
                        ("no_sale_net","trim_net"),("no_sale_n","trim_n"),("proportional_only","base")):
            expected=int(prior[old]) if prior[old] else None
            check(path[now]==expected,"PIP-190 "+now)
        verified+=1
        if rate not in ("standard","lower"):
            continue
        matched=source[w][rate]
        for k in ("n","gross","debits","credits","wins","net","sol","positive_months","negative_months"):
            check(path[k]==matched[k],"PIP-191 "+k)
        for a,b in (("funded_cash","budget_end"),("best","best_sale"),("trim_net","no_sale_net"),("trim_n","no_sale_n")):
            check(path[b]==matched[a],"PIP-191 "+a)
        check(path["draw"]==matched["drawdown"]["largest_amount"]["fall"],"prior drawdown")
        lit=diag["cuts"]["literal"]
        check(lit["net"]==matched["omissions"]["month"]["arithmetic_net"] and lit["removed"]==matched["best_month"],
              "literal month")
        stable+=1
        ledger=[m for m in months if m["window"]==w and m["scenario"]==rate]
        ours=[m for m in statements if m["window"]==w and m["rate"]==rate and m["case"]=="small"]
        for old,new in zip(ledger,ours,strict=True):
            check(old["sale_month"]==new["month"],"month identity")
            for key,k in (("settled_at_start","opening"),("settled_at_end","end"),("sales","n"),("net","net"),
                          ("entry_debits","debits"),("sale_credits","credits"),("free_cash_end","cash_end"),
                          ("cost_still_open","open_cost")):
                check(int(old[key])==new[k],"monthly reconciliation "+key)
            previous_months+=1
    check((verified,stable,previous_months)==(8,4,24),"original checking scope")
    return dict(price_room_accounts=verified,adaptive_stability_accounts=stable,adaptive_stability_months=previous_months)


def combined(paths,diagnostics,bounds,tolerances,original,refs):
    tables={(p["window"],p["case"],p["rate"]):p for p in paths}
    detail={(p["window"],p["case"],p["rate"]):p for p in diagnostics}
    limits={(p["window"],p["case"],p["rate"],p["mode"]):p for p in bounds}
    witnesses={(p["window"],p["case"],p["rate"],p["mode"]):p for p in tolerances}
    summary=[]
    for c,spec in CASES.items():
        for r,(q,f) in RATES.items():
            paired=dict(case=c,rate=r)
            common={}
            for mode in ("all","sale","month"):
                data=[limits[w,c,r,mode] for w in WINDOWS]
                extra=min(t["extra_q"] for t in data) if all(t["extra_q"] is not None for t in data) else None
                points={}
                if extra is not None:
                    for w in WINDOWS:
                        ticket=[e for e in original if e["window"]==w]
                        ratios=[float.fromhex(e["ratio_hex"]) for e in ticket]
                        periods=[month(e["sale"]) for e in ticket]
                        total=q+extra
                        sol=pre_fixed(spec[1],total,float.fromhex(refs[w]["ratio_hex"]))-2*f
                        computed=accounts.variant(accounts.pricing(spec[1],ratios,total,f),periods,mode,spec,f,ticket,sol)
                        check(computed["net"]>0,"common profitability")
                        points[w]=computed
                common[mode]=dict(common_extra_q=extra,at_common_limit=points,
                    budgets_at_limit=bool(points) and all(p["first_failure"] is None for p in points.values()),
                    both_beat_cash_sol_at_base=all(witnesses[w,c,r,mode]["initial"]["passes_budget_comparison"] for w in WINDOWS),
                    both_at_least_100=all(witnesses[w,c,r,mode]["initial"]["count_100"] for w in WINDOWS))
            paired["tests"]=common
            paired["both_all_months_one"]=all(detail[w,c,r]["all_reach_one"] for w in WINDOWS)
            paired["both_compound_equivalents_at_least_one"]=all(tables[w,c,r]["budget_end"] is not None and
                                detail[w,c,r]["settled_gain_percent"]["reaches_compound_target"] for w in WINDOWS)
            summary.append(paired)
    bridge=[]
    for w in WINDOWS:
        for r,(q,fee) in RATES.items():
            a,b,x=[tables[w,c,r] for c in ("small","idle","scaled")]
            check(all(a[k]==b[k] for k in ("gross","proportional_only","net","fixed_only","debits","credits","sol","n")),
                  "idle balance cannot change arithmetic")
            naive=a["net"]*5000
            fixed_delta=(5000-1)*2*fee*a["n"]
            rounding=x["proportional_only"]-5000*a["proportional_only"]
            check(naive+fixed_delta+rounding==x["net"],"decomposition")
            bridge.append(dict(window=w,rate=r,small_net=a["net"],idle_net=b["net"],scaled_net=x["net"],
                               naive_net_times_5000=naive,fixed_difference=fixed_delta,flooring_difference=rounding))
    return summary,bridge


def generate():
    seal=sealed()
    old,refs=originals()
    paths,details,months,flags,sales,bounds,tolerances=[],[],[],[],[],[],[]
    for w in WINDOWS:
        events=[r for r in old if r["window"]==w]
        for c in CASES:
            for r in RATES:
                path,more,monthlies,signals,prices,limits,witness=accounts.account(w,c,r,events,refs[w])
                paths.append(path)
                details.append(more)
                months.extend(monthlies)
                flags.extend(signals)
                sales.extend(prices)
                bounds.extend(limits)
                tolerances.extend(witness)
    joint,scale=combined(paths,details,bounds,tolerances,old,refs)
    archive_checks=previous(paths,details,months)
    check((len(old),len(paths),len(months),len(bounds),len(sales))==(248,24,144,72,2976),"coverage totals")
    check(sealed()==seal,"code during execution")
    files={"Code.json":seal}
    for name,doc in (("Original.json",old),("Controls.json",refs),("Accounts.json",paths),
                    ("Monthly.json",months),("MonthChecks.json",flags),("Details.json",details),("Sales.csv",csv_body(sales)),
                    ("Slippage.json",bounds),("Tolerance.json",tolerances),("Both.json",joint),("Scaling.json",scale)):
        files[name]=record(name,doc)
    receipt=dict(task="PIP-197",freeze=PIN,sha256=files,periods=2,unique_purchases=len(old),
             repeated_sales=len(sales),accounts=len(paths),monthly=len(months),limits=len(bounds),original_checks=archive_checks)
    record("Receipt.json",receipt)
    for p in paths:
        print(*(p[k] for k in ("window","case","rate","gross","net","budget_end","no_sale_net","no_month_net","above_one")))
    for j in joint:
        if j["case"]=="scaled":
            print(j["rate"],{k:d["common_extra_q"] for k,d in j["tests"].items()})


if __name__=="__main__":
    check(sys.argv[1:] in (["seal"],["check"],["run"]),"check, seal or run")
    if sys.argv[1]=="check":
        inputs()
        print(checks.test())
    elif sys.argv[1]=="seal":
        print(sealed(True))
    else:
        generate()
