"""Post-score independent PIP-197 comparison. Every substantive result field is checked."""
from collections import Counter
from decimal import Decimal,localcontext
from pathlib import Path
from datetime import datetime,UTC
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
LEAD=HERE.parent
critic=runpy.run_path(str(HERE/"check.py"))
s=critic["src"]
read,digest,save,require,pre,RATES,CASES=(s[k] for k in ("read","digest","save","require","pre","RATES","CASES"))
get=lambda path:json.loads(read(path))
independent=lambda name:get(HERE/(name+".json"))
counts=Counter()
deltas=[]


def seal(create):
    critic["seal"]()
    read(HERE/"Independent.json","90ff3a5fcbda128e6e3beadb73315f4b32f65ba633a41422621bfdfefb74efff")
    for base,report in ((HERE,"Independent.json"),(LEAD,"Receipt.json")):
        for name,pin in get(base/report)["sha256"].items():
            read(base/name,pin)
    hashes={name:digest(read(HERE/name)) for name in ("Independent.json","compare.py","../Receipt.json")}
    if create and not (HERE/"CompareSeal.json").exists():
        save("CompareSeal.json",dict(sha256=hashes,utc=datetime.now(UTC).isoformat()))
    require(independent("CompareSeal")["sha256"]==hashes,"comparison seal")
    return digest(read(HERE/"CompareSeal.json"))


def same(group,a,b,where=""):
    if isinstance(a,Decimal):
        require(type(b) is str,group+" percent type "+where)
        difference=abs(a-Decimal(b))
        require(difference<=Decimal("0.00000000000051"),group+" percent "+where)
        deltas.append(difference)
        counts[group]+=1
        return
    require(type(a) is type(b),group+" type "+where)
    if isinstance(a,dict):
        require(a.keys()==b.keys(),group+" fields "+where)
        for k in a:
            same(group,a[k],b[k],where+"."+k)
    elif isinstance(a,list):
        require(len(a)==len(b),group+" length "+where)
        for i,(x,y) in enumerate(zip(a,b,strict=True)):
            same(group,x,y,where+"."+str(i))
    else:
        require(a==b,f"{group} {where} expected {a!r} encountered {b!r}")
        counts[group]+=1


def check_file(name,rows,keys="window case rate"):
    if name=="Sales.csv":
        original=s["csv_rows"](LEAD/name)
        rows=[{k:str(v) if v is not None else "" for k,v in row.items()} for row in rows]
    else:
        original=get(LEAD/(name+".json"))
    sort_key=lambda row:tuple(row[k] for k in keys.split())
    require(len(set(map(sort_key,rows)))==len(rows),"duplicate "+name)
    same(name,sorted(rows,key=sort_key),sorted(original,key=sort_key))


def pick(row,fields):
    return {name:row[name] for name in fields.split()}


def failure(result):
    x=result["first_failure"]
    if x is None:
        return None
    return dict(available=x["limit"],cash=x["cash_before"],decision=x["decision"],index=x["closed"],
                required=x["required"])


def cut(row):
    return dict(above_cash=row["beats_cash"],above_sol=row["beats_sol"],budget_end=row["budget_end"],
                count_100=row["enough_sales"],first_failure=failure(row),gain=row["removed"],n=row["n"],
                net=row["net"],passes_budget_comparison=row["beats_both_funded"],removed=row["removed_key"])


def point(st,case,rate,sol_ratio,extra):
    if st is None:
        return None
    start,p,_=CASES[case]
    f=RATES[rate][1]
    n,q=st["net"],st["q"]
    sol=pre(p,q,sol_ratio)-2*f
    out=dict(above_cash=n>0,above_sol=n>sol,budget_end=start+n if st["funded"] else None,
             count_100=st["n"]>=100,first_failure=failure(st),gain=st["removed"],n=st["n"],net=n,
             passes_budget_comparison=st["funded"] and n>max(0,sol),removed=st["removed_key"])
    if extra:
        out.update(sol=sol,total_q=q)
    return out


def original(periods):
    bars,meta=s["raw"]()
    dates=[]
    controls={}
    earlier=get(s["LAB"]/"run01/arm-11.json")["books"]["majors"]["outcomes"]
    for w,p in periods.items():
        for t in p["sales"]:
            dates.append(dict(window=w,**pick(t,"decision entry sale reason symbol ratio_hex")))
        first,last=s["stamp"](s["WINDOWS"][w][0])+3600,s["stamp"]("2026-02" if w=="validation" else "2026-08")-3600
        baseline,=[x for x in earlier if x["scenario"]=="standard" and x["phase"]==w]
        controls[w]=dict(entry=first,entry_hex=bars["SOLUSDT"][first][0].hex(),sale=last,
            exit_hex=bars["SOLUSDT"][last][0].hex(),missing=0,months=s["WINDOWS"][w],ratio_hex=p["sol_ratio_hex"],
            reviews=(last-first+7200)//21600,stops=p["stops"],triggers=baseline["audit"]["signals"])
    check_file("Original",dates,"window decision")
    same("Controls",controls,get(LEAD/"Controls.json"))


def account_tables(paths,periods):
    main,monthly,details,audit,ledger=[],[],[],[],[]
    for x in paths.values():
        identity=pick(x,"window case rate")
        w,case,rate=x["window"],x["case"],x["rate"]
        p=x["principal"]
        q,f=RATES[rate]
        main.append(pick(x,"above_fixed above_one at_least_ten_thousand best_month best_sale budget_end case "+
             "ceiling credits debits draw first_block fixed_only gross n negative_months net no_month_n "+
             "no_month_net no_sale_n no_sale_net positive_months principal proportional_only rate sol start stops window wins"))
        begin,end=x["start"],x["start"]+x["net"]
        ratio=Decimal(end)/Decimal(begin)
        percent=dict(constant_monthly_pct=(ratio**(Decimal(1)/6)-1)*100,
                     six_month_pct=(ratio-1)*100,reaches_compound_target=end*100**6>=begin*101**6)
        details.append(dict(**identity,
            all_reach_fixed=all(y["net"]*100>=begin for y in x["monthly"]) and x["budget_end"] is not None,
            all_reach_one=x["every_month_at_least_one"],arithmetic_end=end,
            cuts={mode:cut(value) for mode,value in x["omissions"].items()},
            equals_fixed=x["exactly_fixed"],equals_one=x["exactly_one"],fixed_cost=x["fixed_cost"],
            flat_months=x["flat_months"],highest_month_value=max(r["net"] for r in x["monthly"]),
            lowest_month_value=min(r["net"] for r in x["monthly"]),
            original_cap_budget_end=x["budget_end"] if x["original_limits_allowed"] else None,
            original_caps_compatible=x["original_limits_allowed"],proportional_cost=x["proportional_cost"],
            settled_gain_percent=percent,sol_end=x["sol_budget_end"],sol_exceeds_original_principal=p>620000))
        trades=periods[w]["sales"]
        previous=begin
        funded=True
        net=[]
        for t in trades:
            ratio_raw=float.fromhex(t["ratio_hex"])
            gain=pre(p,q,ratio_raw)-2*f
            net.append(gain)
            funded=funded and p+2*f<=min(previous//10,x["ceiling"])
            settled=previous+gain
            ledger.append(dict(**identity,**pick(t,"decision entry symbol sale reason ratio_hex"),principal=p,
                 q=q,f=f,gross=pre(p,0,ratio_raw),debit=p+f,credit=p+gain+f,net=gain,arithmetic_end=settled,
                 cash_before=previous,budget_end=settled if funded else None))
            previous=settled
        require(previous==end,"ledger identity")
        for row in x["monthly"]:
            monthly.append(dict(**identity,**pick(row,"month opening n net end debits credits cash_end open_cost")))
            settled=[i for i,t in enumerate(trades) if t["sale_month"]==row["month"]]
            audit.append(dict(**identity,**pick(row,"month above_fixed above_one at_least_ten_thousand open_symbol purchases"),
                cross_in=sum(trades[i]["buy_month"]!=row["month"] for i in settled),
                equals_fixed=row["exactly_fixed"],equals_one=row["exactly_one"],
                percent=100*Decimal(row["net"])/row["opening"],stops=sum(trades[i]["reason"]=="stop" for i in settled),
                wins=sum(net[i]>0 for i in settled)))
    check_file("Accounts",main)
    check_file("Monthly",monthly,"window case rate month")
    check_file("MonthChecks",audit,"window case rate month")
    check_file("Sales.csv",ledger,"window case rate decision")
    check_file("Details",details)


def limits(paths,periods):
    slip,proof=[],[]
    for key,h in independent("Slippage").items():
        w,case,rate,mode=key.split("|")
        identity=dict(window=w,case=case,rate=rate,mode=mode)
        slip.append(dict(**identity,**pick(h,"at_cap at_failure cap_q extra_q fail_q original_q")))
        record=lambda st:point(st,case,rate,float.fromhex(periods[w]["sol_ratio_hex"]),True)
        proof.append(dict(**identity,**{"pass":record(h["passing"]),"fail":record(h["failure"]),
                                        "initial":record(h["at_start"])}))
    check_file("Slippage",slip,"window case rate mode")
    check_file("Tolerance",proof,"window case rate mode")
    shared=independent("Both")
    both=[]
    for case in CASES:
        for rate in RATES:
            states=[paths["|".join((w,case,rate))] for w in periods]
            tests={}
            for mode in ("all","sale","month"):
                common=shared["|".join((case,rate,mode))]
                cuts=[st["omissions"][mode] for st in states]
                points={w:point(item,case,rate,float.fromhex(periods[w]["sol_ratio_hex"]),False)
                        for w,item in (common["at_common"] or {}).items()}
                tests[mode]=dict(at_common_limit=points,both_at_least_100=all(v["n"]>=100 for v in cuts),
                    both_beat_cash_sol_at_base=all(v["beats_both_funded"] for v in cuts),
                    budgets_at_limit=bool(points) and all(v["budget_end"] is not None for v in points.values()),
                    common_extra_q=common["common_extra"])
            both.append(dict(case=case,rate=rate,tests=tests,
                both_all_months_one=all(v["every_month_at_least_one"] for v in states),
                both_compound_equivalents_at_least_one=all(v["meets_growth_target"] for v in states)))
    check_file("Both",both,"case rate")
    scale=[]
    for key,e in independent("Scaling").items():
        w,rate=key.split("|")
        scale.append(dict(window=w,rate=rate,small_net=e["same_62c_net"],idle_net=e["same_62c_net"],
            scaled_net=e["scaled_net"],fixed_difference=e["unchanged_fixed_charge_effect"],
            flooring_difference=e["per_sale_flooring_and_float_residue"],
            naive_net_times_5000=e["mechanical_multiple"]))
    check_file("Scaling",scale,"window rate")


def compare():
    pin=seal(False)
    with localcontext() as ctx:
        ctx.prec=50
        paths=independent("Paths")
        periods=independent("Bars")["periods"]
        original(periods)
        account_tables(paths,periods)
        limits(paths,periods)
    results=dict(matches=dict(counts),matched_values=sum(counts.values()),disagreements=0,
        displayed_percentages=len(deltas),max_abs_percentage_point_error=str(max(deltas)),
        compare_seal=pin,exact_nondisplay_fields=sum(counts.values())-len(deltas))
    require(pin==seal(False),"input change")
    print(save("Comparison.json",results))
    print(results)


if __name__=="__main__":
    cmd,=sys.argv[1:]
    if cmd=="seal":
        print(seal(True))
    elif cmd=="compare":
        compare()
    else:
        raise ValueError("seal or compare")
