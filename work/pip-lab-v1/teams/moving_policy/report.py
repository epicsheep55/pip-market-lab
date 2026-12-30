"""Seal prior evidence before generating the PIP-206 continuous balance histories."""
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from source_clock import (HERE, HISTORY, PLAN, SCHEMA, YEAR, PREFIX, UNIT, HOUR, RATES,
                         runtime,check,get,save,digest,json_bytes,csv_bytes,first,ym,iso)
from reinvest import (ACCOUNT_KEYS, MONTH_KEYS, TRADE_KEYS, CASES, START, FLAT, FOUR, TEN, build)
from precheck import evidence

SOURCES=("Plan.md","Comparison.md","source_clock.py","reinvest.py","precheck.py","report.py")
ORIGINAL=("Clock.json","Selections.csv","Preflight.json")


def hashes(names):
    return {name:digest(get(HERE/name)) for name in names}


def sealed():
    return json_bytes(dict(study="PIP-206",plan=PLAN,schema=SCHEMA,prior=HISTORY,methods=hashes(SOURCES),
                         tests=hashes(ORIGINAL),cases=list(CASES),profiles=RATES,horizons=PREFIX))


def preflight(create):
    start=hashes(SOURCES)
    clock,files=evidence()
    check(start==hashes(SOURCES) and set(files)==set(ORIGINAL))
    for label,body in files.items():
        if create:
            save(label,body)
        else:
            get(HERE/label,digest(body))
    locked=sealed()
    if create:
        save("Freeze.json",locked)
    else:
        get(HERE/"Freeze.json",digest(locked))
    print("Original schedules and nominal accounts verified",digest(locked),flush=True)
    return clock,digest(locked)


def month_detail(clock,case,rate,path):
    output=[]
    lookup={row["decision"]:row for row in clock["entries"]}
    by_date={row["month"]:row for row in clock["choices"]}
    for record in path["monthly"]:
        month=record["month"]
        opened=[t for t in path["trades"] if ym(t[2])==month]
        sales=[t for t in path["trades"] if ym(t[3])==month]
        carried=[t for t in sales if ym(t[2])<month]
        check(len(carried)<=1 and len(sales)==record["n"] and len(opened)==record["buys"])
        old=by_date[month]
        gross=sum(t[10] for t in sales)
        fees=gross-record["net"]
        fixed=2*len(sales)*RATES[rate][1]
        check(fees>=fixed and record["end"]==record["cash_end"]+record["open_cost"])
        output.append(dict(case=case,rate=rate,**record,role=old["role"],role_name=old["role_name"],
              prior_paper_net=old["prior_paper_net"],prior_paper_sales=old["prior_paper_sales"],
              gross=gross,fees=fees,fixed=fixed,proportional=fees-fixed,
              opening_ticket=opened[0][7] if opened else None,minimum=min((t[7] for t in opened),default=None),
              maximum=max((t[7] for t in opened),default=None),last_ticket=opened[-1][7] if opened else None,
              turnover=sum(t[7] for t in opened),positive_sales=sum(t[11]>0 for t in sales),
              carried_sales=len(carried),carried_net=sum(t[11] for t in carried),
              carried_role=lookup[carried[0][0]]["role"] if carried else None,
              carried_symbol=carried[0][1] if carried else None,return_pct=round(100*record["net"]/record["opening"],10),
              earned_four=record["net"]>=FOUR,earned_ten=record["net"]>=TEN,
              cumulative=record["end"]-START,idle=old["idle"],busy=old["busy"],
              exposed_hours=old["exposed_hours"],span_hours=old["reviews"]*6))
    return output


def files(clock):
    paths,details,omissions,tests=build(clock)
    monthly,accounts,sales,expanded,controls=[],[],[],[],[]
    for key,case_data in paths.items():
        case,rate=key.split("|")
        fields=dict(case=case,rate=rate)
        check(set(case_data)=={"trades","monthly","year","full"})
        for horizon in PREFIX:
            row=case_data[horizon]
            check(tuple(row)==ACCOUNT_KEYS)
            accounts.append(dict(**fields,horizon=horizon,**row))
            if case=="moving":
                controls.append(dict(rate=rate,horizon=horizon,**details[key][horizon]["control"]))
        for month in case_data["monthly"]:
            check(tuple(month)==MONTH_KEYS)
            monthly.append(dict(**fields,**month))
        for t in case_data["trades"]:
            sales.append(dict(**fields,**dict(zip(TRADE_KEYS,t,strict=True))))
        expanded.extend(month_detail(clock,case,rate,case_data))
        if case_data["full"]["first_block"] is None:
            check(len(case_data["trades"])==112 and len(case_data["monthly"])==16)
            check(sum(m["net"] for m in case_data["monthly"][:12])==case_data["year"]["net"])
            check(sum(m["net"] for m in case_data["monthly"][12:])==
                  case_data["full"]["net"]-case_data["year"]["net"])
            check(sum(t[11] for t in case_data["trades"] if t[3]<first(YEAR))==case_data["year"]["net"])
    check(len(controls)==6 and len(accounts)==12 and len(paths)==6)
    tests["counts"]=dict(paths=len(paths),horizons=len(accounts),funded_records=len(sales),months=len(monthly),
                          candidate_starts=len(clock["entries"]),original_role_months=12*len(clock["choices"]))
    results={"Paths.json":json_bytes(paths),"Accounts.csv":csv_bytes(accounts,("case","rate","horizon",*ACCOUNT_KEYS)),
             "Monthly.csv":csv_bytes(monthly,("case","rate",*MONTH_KEYS)),
             "Sales.csv":csv_bytes(sales,("case","rate",*TRADE_KEYS)),"Breakdown.csv":csv_bytes(expanded),
             "Details.json":json_bytes(details),"Omissions.json":json_bytes(omissions),
             "Controls.csv":csv_bytes(controls),"Tests.json":json_bytes(tests)}
    return results


def release(lock,owners):
    check(all(re.fullmatch("[0-9a-f]{64}",p) for p in (lock,owners)))
    check(not (HERE/"Failure.json").exists(),"previous failure preserved")
    get(HERE/"Freeze.json",lock)
    check(lock==digest(sealed()))
    import json
    receipts=json.loads(get(HERE/"Locks.json",owners))
    check(receipts["lead"]==lock)
    for team in ("second_reader","counterexample"):
        get(HERE/team/"Freeze.json",receipts[team])
    clock,again=preflight(False)
    check(again==lock)
    try:
        hashes_out={label:save(label,body) for label,body in files(clock).items()}
        receipt=json_bytes(dict(project="PIP-206",freeze=lock,locks=owners,files=hashes_out))
        print("Saved and checked",save("Computed.json",receipt))
    except Exception as exc:
        if not (HERE/"Computed.json").exists():
            last=exc.__traceback__
            while last.tb_next:
                last=last.tb_next
            save("Failure.json",json_bytes(dict(reason=type(exc).__name__,freeze=lock,locks=owners,
                filename=Path(last.tb_frame.f_code.co_filename).name,line=last.tb_lineno)))
        raise


if __name__=="__main__":
    runtime()
    args=sys.argv[1:]
    if args in (["lock"],["check"]):
        preflight(args[0]=="lock")
    else:
        check(len(args)==3 and args[0]=="run","use lock, check or run with two digests")
        release(args[1],args[2])
