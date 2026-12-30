"""Fixed comparisons, exact equal-weight accounting and timing attribution."""
import csv
import io
import json
import sys
from collections import Counter,defaultdict
from datetime import datetime,UTC
from itertools import product
from pathlib import Path
from statistics import median

ROOT=Path(__file__).resolve().parent
START=8_000_000
CASES=list(product(("validation","later"),("Growth","Flat"),("standard","stress","lower")))


def rows(name):
    with (ROOT/name).open(encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))


def table(records):
    stream=io.StringIO(newline="")
    w=csv.DictWriter(stream,list(records[0]),lineterminator="\n")
    w.writeheader()
    w.writerows(records)
    return stream.getvalue().encode()


def case(r):
    return r["phase"],r["sizing"],r["cost"]


def group(records,fn):
    out=defaultdict(list)
    for r in records:
        out[fn(r)].append(r)
    return out


def money(row,field="final"):
    assert row["complete"]=="True" and int(row["missing"])==int(row["source_censored"])==0
    return int(row[field])


def distribution(meta,kind,items,monthly,actual):
    """Account outcomes, never a mean of individual trade returns."""
    values=[money(r) for r in items]
    count=len(items)
    assert count>0 and len({r["schedule"] for r in items})==count
    return dict(**meta,comparison=kind,paths=count,mean_final_numerator=sum(values),denominator=count,
                mean_final=round(sum(values)/count,6),mean_net=round(sum(values)/count-START,6),
                median_final=median(values),above_cash=sum(n>START for n in values),
                below_cash=sum(n<START for n in values),at_cash=values.count(START),
                above_monthly=sum(n>monthly for n in values),tied_monthly=values.count(monthly),
                below_monthly=sum(n<monthly for n in values),above_actual_matched10=sum(n>actual for n in values),
                tied_actual_matched10=values.count(actual),
                without_best_positive=sum(money(r,"without_best")>0 for r in items),
                sales_min=min(money(r,"sales") for r in items),sales_max=max(money(r,"sales") for r in items),
                hours_min=min(money(r,"exposed_hours") for r in items),hours_max=max(money(r,"exposed_hours") for r in items),
                overlap_rejections=sum(money(r,"overlap") for r in items),
                affordability_rejections=sum(money(r,"rejected") for r in items),
                paths_with_rejections=sum(money(r,"rejected")>0 for r in items))


def same_trade(r):
    return tuple(r[k] for k in ("symbol","decision","entry","observed","kind"))


def utc(t):
    return datetime.fromtimestamp(int(t),UTC).strftime("%Y-%m-%dT%H:%MZ")


def paired(meta,name,target,base):
    """Positive amounts favor the target, unique base trades subtract from target."""
    a={same_trade(r):r for r in target}
    b={same_trade(r):r for r in base}
    assert len(a)==len(target) and len(b)==len(base)
    detail=[]
    for key in sorted(a.keys()|b.keys(),key=lambda k:(int(k[1]),int(k[2]),int(k[3]),k[0],k[4])):
        t,d=a.get(key),b.get(key)
        k="shared" if t and d else "target_only" if t else "baseline_only"
        net_a=int(t["net"]) if t else 0
        net_b=int(d["net"]) if d else 0
        detail.append(dict(**meta,comparison=name,match=k,symbol=key[0],decision=utc(key[1]),entry=utc(key[2]),
            sale=utc(key[3]),reason=key[4],target_role=t["role"] if t else "",baseline_role=d["role"] if d else "",
            target_stake=t["stake"] if t else "",baseline_stake=d["stake"] if d else "",
            target_net=net_a if t else "",baseline_net=net_b if d else "",delta=net_a-net_b))
    result=dict(**meta,comparison=name,target_sales=len(a),baseline_sales=len(b),delta=sum(r["delta"] for r in detail))
    for label in ("shared","target_only","baseline_only"):
        part=[r for r in detail if r["match"]==label]
        result[label+"_count"]=len(part)
        result[label+"_delta"]=sum(p["delta"] for p in part)
    result["shared_size_changes"]=sum(r["match"]=="shared" and r["target_stake"]!=r["baseline_stake"] for r in detail)
    result["same_ledger"]=int(len(a)==len(b) and
        all(k in b and all(v==b[k][f] for f,v in r.items() if f not in ("schedule","policy")) for k,r in a.items()))
    assert result["delta"]==sum(int(r["net"]) for r in target)-sum(int(r["net"]) for r in base)
    return result,detail


def analyze():
    paths=group(rows("Paths.csv"),case)
    policies=group(rows("Policies.csv"),case)
    positions=group(rows("Positions.csv"),lambda r:case(r)+(r["policy"],))
    months=group(rows("Months.csv"),lambda r:case(r)+(r["schedule"],))
    labels=json.loads((ROOT/"InputChecks.json").read_bytes())["roles"]
    controls=json.loads((ROOT/"Controls.json").read_bytes())
    choices=group(rows("Choices.csv"),lambda r:r["phase"])
    masks,comparisons,summary,matched,details,attribution,results,calendar_rows=[],[],[],[],[],[],[],[]
    for k in CASES:
        phase,size,cost=k
        keys=dict(phase=phase,sizing=size,cost=cost)
        strategy={r["policy"]:r for r in policies[k]}
        assert len(strategy)==26
        picker=strategy["Monthly"]
        follower=strategy["Matched10"]
        always=strategy["Always10"]
        monthly,actual,all_long=map(money,(picker,follower,always))
        eligible=[r for r in paths[k] if r["positive"]=="1"]
        timing=[r for r in paths[k] if r["timing"]=="1"]
        constants=[strategy[f"Matched{role:02d}"] for role in range(1,13)]
        assert len(eligible)==(300 if phase=="validation" else 20)
        assert len(timing)==(1 if phase=="validation" else 15)
        assert follower["schedule"] in {r["schedule"] for r in timing}
        choices_by_month=choices[phase]
        assert len(choices_by_month)==6
        for r in eligible:
            for pick,info in zip(r["schedule"].split("-"),choices_by_month,strict=True):
                assert pick in (info["positive_ids"].split("-") if info["active"]=="1" else ["0"])
        distributions={}
        for label,items in (("positive",eligible),("constant",constants),("timing",timing)):
            ref=distribution(keys,label,items,monthly,actual)
            comparisons.append(ref)
            distributions[label]=ref
        for i,r in enumerate(constants,1):
            other=strategy[f"Always{i:02d}"]
            assert all((int(v)==i if x["active"]=="1" else int(v)==0)
                       for v,x in zip(r["schedule"].split("-"),choices_by_month,strict=True))
            matched.append(dict(**keys,role=i,name=labels[str(i)],active=r["schedule"],matched=money(r),
                                always=money(other),skipping_effect=money(r)-money(other),picker_minus_matched=monthly-money(r),
                                sales=money(r,"sales"),wins=money(r,"wins"),hours=money(r,"exposed_hours"),
                                costs=money(r,"fees"),without_best=money(r,"without_best"),
                                blocked=money(r,"rejected"),carry=money(r,"cross_month_sales")))
        for r in timing:
            cash=[x["month"] for x,n in zip(choices_by_month,r["schedule"].split("-"),strict=True) if n=="0"]
            annual=months[k+(r["schedule"],)]
            assert len(annual)==6 and all(not int(m["purchases"]) for m in annual if m["month"] in cash)
            masks.append(dict(**keys,schedule=r["schedule"],cash_instructions=" ".join(cash),
                actual=int(r["schedule"]==follower["schedule"]),final=money(r),net=money(r,"net"),
                sales=money(r,"sales"),fees=money(r,"fees"),hours=money(r,"exposed_hours"),
                carried_sales_in_cash=sum(int(m["sales"]) for m in annual if m["month"] in cash),
                cash_instruction_hours_exposed=sum(int(m["exposed_hours"]) for m in annual if m["month"] in cash),
                cash_instruction_net=sum(int(m["net"]) for m in annual if m["month"] in cash),
                delta_vs_actual=money(r)-actual,without_best=money(r,"without_best")))
        for policy in ("Monthly","Matched10","Always10","Seed202"):
            r=strategy[policy]
            for m in months[k+(r["schedule"],)]:
                calendar_rows.append(dict(**keys,policy=policy,month=m["month"],role=m["role"],
                   label=labels.get(m["role"],"Cash"),purchases=m["purchases"],sales=m["sales"],
                   carried=m["from_prior_month"],net=m["net"],settled=m["ending_settled"],
                   available=m["available"],exposed_hours=m["exposed_hours"],end_open=m["open_at_end"]))
        for name,target,base in (("mask","Matched10","Always10"),("choice","Monthly","Matched10")):
            delta,trades=paired(keys,name,positions[k+(target,)],positions[k+(base,)])
            assert delta["delta"]==money(strategy[target])-money(strategy[base])
            if phase=="later" and name=="choice":
                assert delta["same_ledger"]==1
            attribution.append(delta)
            details.extend(trades)
        assert monthly-START==(all_long-START)+(actual-all_long)+(monthly-actual)
        sol=controls[f"majors/{phase}/{cost}"]["sol_final"]
        entry=dict(**keys,picker_final=monthly,picker_net=monthly-START,always_long=all_long,
                   matched_long=actual,long_all_months_net=all_long-START,
                   skipping_effect=actual-all_long,picking_effect=monthly-actual,
                   vs_always_long=monthly-all_long,vs_sol=monthly-sol,sol_final=sol,
                   uniform_positive_mean=distributions["positive"]["mean_final"],
                   uniform_constant_mean=distributions["constant"]["mean_final"],
                   seeded_example=money(strategy["Seed202"]),sales=money(picker,"sales"),
                   without_best=money(picker,"without_best"),without_asset=money(picker,"without_asset"),
                   without_month=money(picker,"without_month"),fees=money(picker,"fees"),gross=money(picker,"gross"),
                   active_months=6-money(picker,"cash_months"),hours=money(picker,"exposed_hours"),
                   forced_active=sum(int(x["forced_positive"]) for x in choices_by_month),
                   direct_switches=money(picker,"direct_switches"),blocked=money(picker,"rejected"))
        summary.append(entry)
        tests=dict(above_cash=monthly>START,above_sol=monthly>sol,above_matched_long=monthly>actual,
                   above_mean_positive=monthly*len(eligible)>sum(money(r) for r in eligible),
                   above_mean_constant=monthly*12>sum(money(r) for r in constants),
                   positive_without_best=entry["without_best"]>0,positive_without_asset=entry["without_asset"]>0,
                   positive_without_month=entry["without_month"]>0,hundred_sales=entry["sales"]>=100,
                   complete=picker["complete"]=="True",fresh=False,size_verified=False)
        results.append(dict(**keys,tests=tests,advance=all(tests.values()),sensitivity_only=cost=="lower"))
    return {name:table(content) for name,content in (
        ("Overview.csv",summary),("Attribution.csv",attribution),("Distribution.csv",comparisons),
        ("Constant.csv",matched),("Timing.csv",masks),("TradePairsOrdered.csv",details),("Calendar.csv",calendar_rows)
    )} | {"Tests.json":(json.dumps(results,indent=2,sort_keys=True)+"\n").encode()}


if __name__=="__main__":
    if sys.version_info[:2]!=(3,12) or not __debug__ or sys.argv[1:] not in (["build"],["check"]):
        raise RuntimeError("Use Python 3.12 -I -S -B with build or check")
    for name,data in analyze().items():
        if name=="TradePairsOrdered.csv":
            initial=(ROOT/"TradePairs.csv").read_bytes()
            assert len(data.splitlines())==len(initial.splitlines())==1147
            assert sorted(initial.splitlines())==sorted(data.splitlines())
        if sys.argv[1]=="build" and not (ROOT/name).exists():
            with (ROOT/name).open("xb") as f:
                f.write(data)
        assert (ROOT/name).read_bytes()==data,name
    print("Twelve cases reconciled by date, role, trade, timing and size.")
